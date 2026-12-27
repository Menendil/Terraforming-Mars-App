package fr.mars.jeu;

import android.bluetooth.BluetoothSocket;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;

/** Une liaison Bluetooth : un message JSON par ligne. */
class Peer {
    interface Listener {
        void line(String line);
        void closed();
    }

    private final BluetoothSocket socket;
    private final ExecutorService writer = Executors.newSingleThreadExecutor();

    Peer(BluetoothSocket socket) {
        this.socket = socket;
    }

    void listen(final Listener listener) {
        new Thread(() -> {
            try (BufferedReader in = new BufferedReader(
                    new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = in.readLine()) != null) listener.line(line);
            } catch (IOException ignored) {
                // liaison coupée
            }
            close();
            listener.closed();
        }).start();
    }

    void send(final String line) {
        try {
            writer.execute(() -> {
                try {
                    OutputStream out = socket.getOutputStream();
                    out.write((line + "\n").getBytes(StandardCharsets.UTF_8));
                    out.flush();
                } catch (IOException e) {
                    close();
                }
            });
        } catch (RejectedExecutionException ignored) {
            // liaison déjà fermée
        }
    }

    void close() {
        writer.shutdown();
        try {
            socket.close();
        } catch (IOException ignored) {
            // rien à faire
        }
    }
}
