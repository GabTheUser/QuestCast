package com.questcast.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.util.Log;
import android.view.Display;

import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;

/**
 * Owns the screen-capture token for as long as sharing is on, answers discovery broadcasts,
 * and serves one PC at a time after it presents the correct code.
 */
public class CaptureService extends Service {
    static final String TAG = "QuestCast";
    static final String ACTION_STOP = "com.questcast.app.STOP";

    /** UI state, read by MainActivity. */
    enum State { STARTING, WAITING, STREAMING, ERROR }

    interface Listener { void onStatus(); }

    static volatile CaptureService instance;
    private static volatile Listener listener;

    volatile State state = State.STARTING;
    volatile String code = "";
    volatile String clientName = "";
    volatile String error = "";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final SecureRandom random = new SecureRandom();
    private MediaProjection projection;
    private VirtualDisplay virtualDisplay;
    private GlCapture capture;
    private ServerSocket server;
    private DatagramSocket discovery;
    private WifiManager.MulticastLock multicastLock;
    private PowerManager.WakeLock wakeLock;
    private volatile boolean running;
    private volatile Socket client;
    private int failedAttempts;

    static void setListener(Listener l) { listener = l; }

    private void notifyUi() {
        Listener l = listener;
        if (l != null) main.post(l::onStatus);
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (running) return START_NOT_STICKY;
        startForeground(1, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        instance = this;
        running = true;
        newCode();
        try {
            startCapture(intent.getIntExtra("resultCode", 0), intent.getParcelableExtra("data"));
            startNetwork();
            state = State.WAITING;
        } catch (Exception e) {
            Log.e(TAG, "start failed", e);
            error = String.valueOf(e.getMessage());   // MainActivity adds the translated prefix
            state = State.ERROR;
        }
        notifyUi();
        return START_NOT_STICKY;
    }

    private Notification buildNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("cast", Lang.t(this, "Screen sharing", "Трансляция экрана"), NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "cast")
                .setContentTitle(Lang.t(this, "QuestCast is sharing your view", "QuestCast транслирует ваше изображение"))
                .setContentText(Lang.t(this, "Open QuestCast to see the code or stop sharing", "Откройте QuestCast, чтобы увидеть код или остановить трансляцию"))
                .setSmallIcon(android.R.drawable.ic_menu_view)
                .setContentIntent(open)
                .setOngoing(true)
                .build();
    }

    private void newCode() {
        code = String.format("%04d", random.nextInt(10000));
        failedAttempts = 0;
    }

    // ------------------------------------------------------------------ capture

    private void startCapture(int resultCode, Intent data) {
        MediaProjectionManager mpm = getSystemService(MediaProjectionManager.class);
        projection = mpm.getMediaProjection(resultCode, data);
        if (projection == null) throw new IllegalStateException("no projection token");
        projection.registerCallback(new MediaProjection.Callback() {
            @Override public void onStop() {
                Log.i(TAG, "projection stopped by the system");
                main.post(() -> stopSelf());
            }
        }, main);

        Display d = getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        Point size = new Point();
        d.getRealSize(size);
        int w = Math.max(size.x, 16), h = Math.max(size.y, 16);
        Log.i(TAG, "capturing " + w + "x" + h);
        capture = new GlCapture(w, h);
        virtualDisplay = projection.createVirtualDisplay("QuestCast", w, h, 200,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, capture.surface(), null, null);

        PowerManager pm = getSystemService(PowerManager.class);
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "QuestCast:stream");
        wakeLock.acquire();
    }

    // ------------------------------------------------------------------ network

    private void startNetwork() throws IOException {
        WifiManager wm = getApplicationContext().getSystemService(WifiManager.class);
        multicastLock = wm.createMulticastLock("QuestCast");
        multicastLock.setReferenceCounted(false);
        multicastLock.acquire();

        server = new ServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(Proto.STREAM_PORT));
        new Thread(this::acceptLoop, "accept").start();

        discovery = new DatagramSocket(null);
        discovery.setReuseAddress(true);
        discovery.setBroadcast(true);
        discovery.bind(new InetSocketAddress(Proto.DISCOVERY_PORT));
        new Thread(this::discoveryLoop, "discovery").start();
    }

    static String deviceName(android.content.Context ctx) {
        String n = Settings.Global.getString(ctx.getContentResolver(), "device_name");
        return n != null && !n.isEmpty() ? n : Build.MODEL;
    }

    /** First IPv4 address of the active network, for display only. */
    String ipAddress() {
        try {
            ConnectivityManager cm = getSystemService(ConnectivityManager.class);
            Network net = cm.getActiveNetwork();
            LinkProperties lp = net == null ? null : cm.getLinkProperties(net);
            if (lp != null) {
                for (LinkAddress la : lp.getLinkAddresses()) {
                    if (la.getAddress() instanceof Inet4Address) return la.getAddress().getHostAddress();
                }
            }
        } catch (Exception ignored) { }
        return "";
    }

    private void discoveryLoop() {
        byte[] buf = new byte[512];
        while (running) {
            try {
                DatagramPacket p = new DatagramPacket(buf, buf.length);
                discovery.receive(p);
                String msg = new String(p.getData(), 0, p.getLength(), StandardCharsets.UTF_8);
                if (!msg.startsWith(Proto.DISCOVER_MAGIC)) continue;
                JSONObject o = new JSONObject();
                o.put("type", "questcast");
                o.put("name", deviceName(this));
                o.put("model", Build.MODEL);
                o.put("port", Proto.STREAM_PORT);
                o.put("version", Proto.VERSION);
                o.put("busy", client != null);
                byte[] reply = o.toString().getBytes(StandardCharsets.UTF_8);
                discovery.send(new DatagramPacket(reply, reply.length, p.getSocketAddress()));
            } catch (Exception e) {
                if (running) Log.w(TAG, "discovery: " + e);
            }
        }
    }

    private void acceptLoop() {
        while (running) {
            try {
                Socket s = server.accept();
                new Thread(() -> handleClient(s), "client").start();
            } catch (IOException e) {
                if (running) Log.w(TAG, "accept: " + e);
            }
        }
    }

    private static void sendLine(OutputStream out, JSONObject o) throws IOException {
        out.write((o.toString() + "\n").getBytes(StandardCharsets.UTF_8));
        out.flush();
    }

    private void handleClient(Socket s) {
        Session session = null;
        try {
            s.setTcpNoDelay(true);
            s.setSoTimeout(5000);
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
            OutputStream out = new BufferedOutputStream(s.getOutputStream(), 1 << 16);
            JSONObject hello = new JSONObject(in.readLine());
            if (!"hello".equals(hello.optString("type"))) throw new IOException("bad hello");

            JSONObject reply = new JSONObject();
            synchronized (this) {
                if (client != null) {
                    reply.put("ok", false).put("error", "busy");
                } else if (!code.equals(hello.optString("code"))) {
                    failedAttempts++;
                    reply.put("ok", false).put("error", "wrong_code");
                    if (failedAttempts >= 5) { newCode(); notifyUi(); }   // slow down guessing
                } else {
                    client = s;
                    clientName = hello.optString("client", s.getInetAddress().getHostAddress());
                    reply.put("ok", true);
                }
            }
            if (!reply.optBoolean("ok")) {
                sendLine(out, reply);
                s.close();
                return;
            }
            reply.put("model", Build.MODEL);
            reply.put("name", deviceName(this));
            reply.put("captureWidth", capture.captureWidth);
            reply.put("captureHeight", capture.captureHeight);
            reply.put("version", Proto.VERSION);
            sendLine(out, reply);
            s.setSoTimeout(0);
            state = State.STREAMING;
            notifyUi();
            Log.i(TAG, "streaming to " + clientName);
            session = new Session(s, in, out, StreamConfig.from(hello.optJSONObject("config")));
            session.run();
        } catch (Exception e) {
            Log.i(TAG, "client ended: " + e);
        } finally {
            if (session != null) session.closeEncoder();
            synchronized (this) {
                if (client == s) {
                    client = null;
                    clientName = "";
                    if (running) state = State.WAITING;
                }
            }
            try { s.close(); } catch (IOException ignored) { }
            notifyUi();
        }
    }

    /** One connected PC: encoder lifecycle + reading config changes. */
    private final class Session implements Encoder.Sink {
        private final Socket socket;
        private final BufferedReader in;
        private final OutputStream out;
        private final ByteBuffer header = ByteBuffer.allocate(12);
        private byte[] chunk = new byte[1 << 16];
        private Encoder encoder;
        private volatile boolean failed;

        Session(Socket s, BufferedReader in, OutputStream out, StreamConfig cfg) throws IOException {
            this.socket = s;
            this.in = in;
            this.out = out;
            synchronized (out) {
                header.clear();
                header.putInt(cfg.codecId());
                out.write(header.array(), 0, 4);
                out.flush();
            }
            configure(cfg);
        }

        void run() throws Exception {
            String line;
            while (!failed && (line = in.readLine()) != null) {
                JSONObject msg = new JSONObject(line);
                if ("config".equals(msg.optString("type"))) configure(StreamConfig.from(msg.optJSONObject("config")));
                else if ("keyframe".equals(msg.optString("type")) && encoder != null) encoder.requestKeyFrame();
            }
        }

        private synchronized void configure(StreamConfig cfg) throws IOException {
            capture.setEncoder(null, null);
            if (encoder != null) encoder.release();
            float cw = cfg.cropW * capture.captureWidth, ch = cfg.cropH * capture.captureHeight;
            double scale = cfg.maxSize > 0 ? Math.min(1.0, cfg.maxSize / (double) Math.max(cw, ch)) : 1.0;
            int[] size = Encoder.fitSize(cfg.mime(), (int) (cw * scale), (int) (ch * scale));
            synchronized (out) {
                header.clear();
                header.putInt((int) (Proto.FLAG_SESSION >>> 32));
                header.putInt(size[0]);
                header.putInt(size[1]);
                out.write(header.array(), 0, 12);
                out.flush();
            }
            encoder = new Encoder(cfg, size[0], size[1], this);
            capture.setEncoder(encoder, new float[] {cfg.cropX, cfg.cropY, cfg.cropW, cfg.cropH});
        }

        @Override
        public void onPacket(ByteBuffer data, long ptsUs, boolean config, boolean keyFrame) throws IOException {
            long head = config ? Proto.FLAG_CONFIG : (ptsUs | (keyFrame ? Proto.FLAG_KEY : 0));
            int n = data.remaining();
            synchronized (out) {
                header.clear();
                header.putLong(head);
                header.putInt(n);
                out.write(header.array(), 0, 12);
                while (data.hasRemaining()) {
                    int k = Math.min(chunk.length, data.remaining());
                    data.get(chunk, 0, k);
                    out.write(chunk, 0, k);
                }
                out.flush();
            }
        }

        @Override
        public void onError(Exception e) {
            // Runs on the encoder's drain thread: only close the socket here. That ends run()
            // on the client thread, whose finally block releases the encoder.
            Log.i(TAG, "stream ended: " + e);
            failed = true;
            try { socket.close(); } catch (IOException ignored) { }
        }

        synchronized void closeEncoder() {
            capture.setEncoder(null, null);
            if (encoder != null) { encoder.release(); encoder = null; }
        }
    }

    // ------------------------------------------------------------------ teardown

    @Override
    public void onDestroy() {
        running = false;
        instance = null;
        try { if (client != null) client.close(); } catch (IOException ignored) { }
        try { if (server != null) server.close(); } catch (IOException ignored) { }
        if (discovery != null) discovery.close();
        if (capture != null) capture.setEncoder(null, null);
        if (virtualDisplay != null) virtualDisplay.release();
        if (projection != null) projection.stop();
        if (capture != null) capture.release();
        if (multicastLock != null) multicastLock.release();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        state = State.STARTING;
        notifyUi();
        super.onDestroy();
    }
}
