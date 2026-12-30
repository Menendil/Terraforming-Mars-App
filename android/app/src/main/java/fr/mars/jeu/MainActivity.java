package fr.mars.jeu;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothServerSocket;
import android.bluetooth.BluetoothSocket;
import android.content.ActivityNotFoundException;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Vibrator;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import android.view.WindowManager;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Écran du jeu (WebView) et transport Bluetooth. Les règles et la partie sont en Python (game/),
 * exécutées seulement sur le téléphone hôte ; les invités affichent ce que l'hôte leur envoie.
 */
public class MainActivity extends Activity {
    private static final UUID SERVICE = UUID.fromString("7c1c2b0e-5b7e-4d0a-9a51-3f6a8d2e4c11");

    private static final int EXPORT = 21, IMPORT = 22;  // fenêtres de fichiers d'Android
    private static final int BIGGEST = 5_000_000;       // octets, comme dans saves.py

    private final ExecutorService game = Executors.newSingleThreadExecutor();  // Python : un appel à la fois
    private final Map<String, Peer> guests = new ConcurrentHashMap<>();        // côté hôte
    private volatile Peer host;                                                // côté invité
    private volatile BluetoothServerSocket server;
    private volatile boolean hosting;
    private volatile int session;  // change à chaque départ : les anciens fils sont ignorés
    private volatile String exported;  // sauvegarde qui attend que l'on choisisse où l'écrire
    private volatile File cards;       // copie des cartes, une fois par lancement
    private WebView web;
    private PyObject python;
    private BroadcastReceiver search;  // recherche de l'hôte en cours

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        python = Python.getInstance().getModule("host");
        restoreName(false);  // si l'application a été tuée pendant une partie
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setWebChromeClient(new WebChromeClient());  // nécessaire pour alert() et confirm()
        web.addJavascriptInterface(new Bridge(), "Native");
        setContentView(web);
        web.loadUrl("file:///android_asset/web/mobile.html");
    }

    /** Ce que l'interface peut demander à l'application. */
    private class Bridge {
        @JavascriptInterface
        public boolean startHost(String code) {
            BluetoothAdapter adapter = readyAdapter("android.permission.BLUETOOTH_ADVERTISE");
            if (adapter == null) return false;
            stop();
            try {
                File data = copyCards();
                File saves = saves();
                game.submit(() -> python.callAttr("setup", data.getPath(), saves.getPath())).get();
                server = adapter.listenUsingInsecureRfcommWithServiceRecord("Mars", SERVICE);  // sans appairage
                rename(adapter, "Mars-" + code);  // les invités cherchent ce nom
            } catch (Exception e) {
                error("Impossible de créer la partie : " + e.getMessage());
                return false;
            }
            hosting = true;
            accept(server, session);
            discoverable();
            return true;
        }

        /** Fenêtre des sauvegardes de ce téléphone, même sans partie ouverte. */
        @JavascriptInterface
        public void library(String line) {
            game.execute(() -> {
                try {
                    if (cards == null) cards = copyCards();
                    toPage(python.callAttr("library", cards.getPath(), saves().getPath(), line).toString());
                } catch (IOException | RuntimeException e) {
                    problem("Sauvegardes indisponibles : " + e.getMessage());
                }
            });
        }

        @JavascriptInterface
        public void saveFile(String name, String text) {
            exported = text;
            pick(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").putExtra(Intent.EXTRA_TITLE, name), EXPORT);
        }

        @JavascriptInterface
        public void openFile() {
            pick(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*"), IMPORT);  // le type JSON est mal reconnu par certaines applis
        }

        @JavascriptInterface
        public void discoverable() {
            try {
                startActivity(new Intent(BluetoothAdapter.ACTION_REQUEST_DISCOVERABLE)
                        .putExtra(BluetoothAdapter.EXTRA_DISCOVERABLE_DURATION, 300));
            } catch (SecurityException e) {
                error("Autorisez « Appareils à proximité » puis réessayez.");
            }
        }

        @JavascriptInterface
        public boolean find(String code) {
            // Android 12+ : autorisation de recherche ; avant : la localisation est exigée par le système.
            BluetoothAdapter adapter = readyAdapter(Build.VERSION.SDK_INT >= 31
                    ? "android.permission.BLUETOOTH_SCAN" : Manifest.permission.ACCESS_FINE_LOCATION);
            if (adapter == null) return false;
            stop();
            final int mine = session;
            runOnUiThread(() -> search(adapter, "Mars-" + code, mine));
            return true;
        }

        @JavascriptInterface
        public void scanQr() {
            runOnUiThread(() -> {
                IntentIntegrator scanner = new IntentIntegrator(MainActivity.this);
                scanner.setDesiredBarcodeFormats(IntentIntegrator.QR_CODE);
                scanner.setPrompt("Visez le QR code de l'hôte");
                scanner.setBeepEnabled(false);
                scanner.setOrientationLocked(false);
                scanner.initiateScan();
            });
        }

        @JavascriptInterface
        public String devices() {
            BluetoothAdapter adapter = readyAdapter(null);
            if (adapter == null) return null;
            JSONArray out = new JSONArray();
            try {
                for (BluetoothDevice device : adapter.getBondedDevices()) {
                    out.put(new JSONObject().put("name", String.valueOf(device.getName()))
                            .put("address", device.getAddress()));
                }
            } catch (JSONException | SecurityException e) {
                error("Liste Bluetooth indisponible : " + e.getMessage());
            }
            return out.toString();
        }

        @JavascriptInterface
        public void join(String address) {
            final BluetoothAdapter adapter = readyAdapter(null);
            if (adapter == null) return;
            stop();
            final int mine = session;
            new Thread(() -> connect(adapter, address, mine)).start();
        }

        @JavascriptInterface
        public void send(String line) {
            if (hosting) {
                receive("local", line);
            } else if (host != null) {
                host.send(line);
            }
        }

        @JavascriptInterface
        public void leave() {
            stop();
        }

        @JavascriptInterface
        public void quit() {
            runOnUiThread(MainActivity.this::finish);
        }

        @JavascriptInterface
        public void vibrate() {
            Vibrator vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (vibrator != null) vibrator.vibrate(150);
        }

        @JavascriptInterface
        public void bluetoothSettings() {
            startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS));
        }
    }

    private File saves() {
        return new File(getFilesDir(), "saves");
    }

    /** Laisse Android demander où écrire ou quoi lire : aucune autorisation de stockage n'est nécessaire. */
    private void pick(Intent intent, int request) {
        runOnUiThread(() -> {
            try {
                startActivityForResult(intent.addCategory(Intent.CATEGORY_OPENABLE), request);
            } catch (ActivityNotFoundException e) {
                problem("Ce téléphone n'a pas d'application pour choisir un fichier.");
            }
        });
    }

    private void writeExport(Uri target) {
        String text = exported;
        exported = null;
        if (text == null) {
            problem("L'export a été interrompu. Recommencez.");
            return;
        }
        try (OutputStream out = getContentResolver().openOutputStream(target, "wt")) {
            if (out == null) throw new IOException("emplacement refusé");
            out.write(text.getBytes(StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException e) {
            problem("Export impossible : " + e.getMessage());
            return;
        }
        tell("note", "Sauvegarde exportée.");
    }

    private void readImport(Uri source) {
        try (InputStream in = getContentResolver().openInputStream(source)) {
            if (in == null) throw new IOException("fichier illisible");
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int n;
            while ((n = in.read(buffer)) > 0) {
                all.write(buffer, 0, n);
                if (all.size() > BIGGEST) throw new IOException("ce fichier est trop gros pour une sauvegarde");
            }
            toPage(new JSONObject().put("type", "file").put("name", fileName(source))
                    .put("text", new String(all.toByteArray(), StandardCharsets.UTF_8)).toString());
        } catch (IOException | JSONException | RuntimeException e) {
            problem("Import impossible : " + e.getMessage());
        }
    }

    private String fileName(Uri source) {
        try (Cursor row = getContentResolver().query(source, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (row != null && row.moveToFirst() && row.getString(0) != null) return row.getString(0);
        }
        return "partie";
    }

    /** Message de la fenêtre des sauvegardes : ne ferme pas la partie, contrairement à error(). */
    private void problem(String text) {
        tell("error", text);
    }

    private void tell(String key, String text) {
        try {
            toPage(new JSONObject().put("type", "library").put(key, text).toString());
        } catch (JSONException ignored) {
            // impossible avec deux chaînes
        }
    }

    /** Bluetooth autorisé et allumé, sinon on le demande et on renvoie null. */
    private BluetoothAdapter readyAdapter(String extra) {
        List<String> missing = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 31
                && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            missing.add(Manifest.permission.BLUETOOTH_CONNECT);
        }
        boolean needed = extra != null && (Build.VERSION.SDK_INT >= 31 || extra.endsWith("LOCATION"));
        if (needed && checkSelfPermission(extra) != PackageManager.PERMISSION_GRANTED) missing.add(extra);
        if (!missing.isEmpty()) {
            requestPermissions(missing.toArray(new String[0]), 1);
            error("Acceptez l'autorisation demandée, puis appuyez de nouveau sur le bouton.");
            return null;
        }
        BluetoothManager manager = (BluetoothManager) getSystemService(Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
        if (adapter == null) {
            error("Ce téléphone n'a pas de Bluetooth.");
            return null;
        }
        if (!adapter.isEnabled()) {
            startActivity(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE));
            return null;
        }
        return adapter;
    }

    /** Le nom Bluetooth porte le code de la partie ; l'ancien nom est remis ensuite. */
    private void rename(BluetoothAdapter adapter, String name) {
        SharedPreferences prefs = getPreferences(Context.MODE_PRIVATE);
        String current = adapter.getName();
        if (current != null && !current.startsWith("Mars-")) prefs.edit().putString("name", current).apply();
        adapter.setName(name);
    }

    private void restoreName(boolean wasHosting) {
        String old = getPreferences(Context.MODE_PRIVATE).getString("name", null);
        BluetoothManager manager = (BluetoothManager) getSystemService(Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
        try {
            // Le changement de nom n'est pas immédiat : après avoir hébergé, on remet l'ancien sans vérifier.
            if (old != null && adapter != null && (wasHosting || (adapter.getName() != null
                    && adapter.getName().startsWith("Mars-")))) adapter.setName(old);
        } catch (SecurityException ignored) {
            // autorisation retirée : rien à faire
        }
    }

    private void search(final BluetoothAdapter adapter, final String wanted, final int mine) {
        if (mine != session) return;
        search = new BroadcastReceiver() {
            private boolean started;

            @Override
            public void onReceive(Context context, Intent intent) {
                if (mine != session) return;
                if (BluetoothAdapter.ACTION_DISCOVERY_STARTED.equals(intent.getAction())) {
                    started = true;
                } else if (BluetoothAdapter.ACTION_DISCOVERY_FINISHED.equals(intent.getAction())) {
                    if (!started) return;  // fin d'une recherche précédente
                    stopSearch();
                    error("Hôte introuvable. Vérifiez le code, rendez l'hôte visible et activez la localisation.");
                } else if (wanted.equals(intent.getStringExtra(BluetoothDevice.EXTRA_NAME))) {
                    BluetoothDevice device = intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE);
                    stopSearch();
                    new Thread(() -> connect(adapter, device.getAddress(), mine)).start();
                }
            }
        };
        IntentFilter filter = new IntentFilter(BluetoothDevice.ACTION_FOUND);
        filter.addAction(BluetoothDevice.ACTION_NAME_CHANGED);
        filter.addAction(BluetoothAdapter.ACTION_DISCOVERY_STARTED);
        filter.addAction(BluetoothAdapter.ACTION_DISCOVERY_FINISHED);
        registerReceiver(search, filter);
        adapter.cancelDiscovery();
        if (!adapter.startDiscovery()) {
            stopSearch();
            error("La recherche Bluetooth n'a pas pu démarrer.");
        }
    }

    private void stopSearch() {
        if (search == null) return;
        unregisterReceiver(search);
        search = null;
        BluetoothManager manager = (BluetoothManager) getSystemService(Context.BLUETOOTH_SERVICE);
        try {
            manager.getAdapter().cancelDiscovery();
        } catch (SecurityException ignored) {
            // pas d'autorisation : aucune recherche à arrêter
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == EXPORT || request == IMPORT) {
            Uri file = result == RESULT_OK && data != null ? data.getData() : null;
            if (file == null) exported = null;  // annulé
            else new Thread(() -> {
                if (request == EXPORT) writeExport(file);
                else readImport(file);
            }).start();
            return;
        }
        IntentResult scan = IntentIntegrator.parseActivityResult(request, result, data);
        if (scan == null) {
            super.onActivityResult(request, result, data);
        } else if (scan.getContents() != null) {
            try {
                toPage(new JSONObject().put("type", "qr").put("text", scan.getContents()).toString());
            } catch (JSONException ignored) {
                // impossible avec deux chaînes
            }
        }
    }

    private void accept(final BluetoothServerSocket listening, final int mine) {
        new Thread(() -> {
            int number = 0;
            while (mine == session) {
                try {
                    BluetoothSocket socket = listening.accept();
                    final String name = "guest" + (++number);
                    final Peer peer = new Peer(socket);
                    guests.put(name, peer);
                    peer.listen(new Peer.Listener() {
                        @Override
                        public void line(String line) {
                            if (mine == session) receive(name, line);
                        }

                        @Override
                        public void closed() {
                            guests.remove(name);
                            if (mine == session) game.execute(() -> route(python.callAttr("disconnect", name)));
                        }
                    });
                } catch (IOException e) {
                    return;  // serveur fermé
                }
            }
        }).start();
    }

    private void connect(BluetoothAdapter adapter, String address, final int mine) {
        try {
            BluetoothSocket socket = adapter.getRemoteDevice(address).createInsecureRfcommSocketToServiceRecord(SERVICE);
            final Peer peer = new Peer(socket);
            host = peer;
            socket.connect();
            if (mine != session) {
                peer.close();
                return;
            }
            peer.listen(new Peer.Listener() {
                @Override
                public void line(String line) {
                    if (mine == session) toPage(line);
                }

                @Override
                public void closed() {
                    if (mine == session) toPage("{\"type\":\"disconnected\"}");
                }
            });
            toPage("{\"type\":\"connected\"}");
        } catch (IOException | SecurityException | IllegalArgumentException e) {
            if (mine == session) error("Connexion impossible. L'hôte a-t-il créé la partie ?");
        }
    }

    private void receive(final String from, final String line) {
        game.execute(() -> {
            try {
                route(python.callAttr("receive", from, line));
            } catch (RuntimeException e) {
                error("Erreur du jeu : " + e.getMessage());
            }
        });
    }

    /** Distribue les réponses de Python : [[destinataire, message], ...]. */
    private void route(PyObject result) {
        try {
            JSONArray out = new JSONArray(result.toString());
            for (int i = 0; i < out.length(); i++) {
                JSONArray item = out.getJSONArray(i);
                String to = item.getString(0), message = item.getString(1);
                if (to.equals("local")) {
                    toPage(message);
                } else {
                    Peer peer = guests.get(to);
                    if (peer != null) peer.send(message);
                }
            }
        } catch (JSONException e) {
            error("Message illisible : " + e.getMessage());
        }
    }

    private void toPage(final String json) {
        runOnUiThread(() -> web.evaluateJavascript("onNative(JSON.parse(" + JSONObject.quote(json) + "))", null));
    }

    private void error(String text) {
        try {
            toPage(new JSONObject().put("type", "error").put("error", text).toString());
        } catch (JSONException ignored) {
            // impossible avec deux chaînes
        }
    }

    /** Python lit les cartes comme de vrais fichiers : on les sort de l'application. */
    private File copyCards() throws IOException {
        File folder = new File(getFilesDir(), "data");
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("dossier des cartes");
        String[] names = getAssets().list("data");
        if (names == null) throw new IOException("cartes introuvables");
        byte[] buffer = new byte[8192];
        for (String name : names) {
            try (InputStream in = getAssets().open("data/" + name);
                 OutputStream out = new FileOutputStream(new File(folder, name))) {
                int n;
                while ((n = in.read(buffer)) > 0) out.write(buffer, 0, n);
            }
        }
        return folder;
    }

    private void stop() {
        session++;
        runOnUiThread(this::stopSearch);
        if (hosting) restoreName(true);
        hosting = false;
        try {
            if (server != null) server.close();
        } catch (IOException ignored) {
            // rien à faire
        }
        server = null;
        for (Peer peer : guests.values()) peer.close();
        guests.clear();
        if (host != null) host.close();
        host = null;
    }

    @Override
    public void onBackPressed() {
        // La question est posée par la page, dans le style du jeu ; si elle ne répond pas, on quitte.
        web.evaluateJavascript("typeof onBack === 'function' && (onBack(), true)", done -> {
            if (!"true".equals(done)) finish();
        });
    }

    @Override
    protected void onDestroy() {
        stop();
        game.shutdown();
        super.onDestroy();
    }
}
