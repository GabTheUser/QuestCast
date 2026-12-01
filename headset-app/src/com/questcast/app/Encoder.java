package com.questcast.app;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Surface;

import java.io.IOException;
import java.nio.ByteBuffer;

/** Hardware video encoder fed through an input Surface; hands encoded packets to a sink. */
final class Encoder {
    interface Sink {
        /** Called on the drain thread. Throwing IOException ends the session. */
        void onPacket(ByteBuffer data, long ptsUs, boolean config, boolean keyFrame) throws IOException;
        void onError(Exception e);
    }

    private static final String TAG = "QuestCast";

    final int width, height;
    private final MediaCodec codec;
    private final Surface input;
    private final Thread drainThread;
    private volatile boolean running = true;

    Encoder(StreamConfig cfg, int width, int height, Sink sink) throws IOException {
        this.width = width;
        this.height = height;
        MediaFormat f = MediaFormat.createVideoFormat(cfg.mime(), width, height);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        f.setInteger(MediaFormat.KEY_BIT_RATE, cfg.bitRate);
        f.setInteger(MediaFormat.KEY_FRAME_RATE, cfg.maxFps);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 10);
        // Keep sending frames while the picture is static, so the PC never waits on a stale image.
        f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 100_000);
        f.setFloat("max-fps-to-encoder", cfg.maxFps);
        f.setInteger(MediaFormat.KEY_PRIORITY, 0);           // realtime
        if (Build.VERSION.SDK_INT >= 30) f.setInteger(MediaFormat.KEY_LATENCY, 1);

        codec = MediaCodec.createEncoderByType(cfg.mime());
        codec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        input = codec.createInputSurface();
        codec.start();
        drainThread = new Thread(() -> drain(sink), "encoder-drain");
        drainThread.start();
        Log.i(TAG, "encoder " + codec.getName() + " " + width + "x" + height + " " + cfg.bitRate + "bps " + cfg.codec);
    }

    Surface inputSurface() { return input; }

    void requestKeyFrame() {
        try {
            Bundle b = new Bundle();
            b.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
            codec.setParameters(b);
        } catch (IllegalStateException ignored) { }
    }

    private void drain(Sink sink) {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        try {
            while (running) {
                int idx = codec.dequeueOutputBuffer(info, 100_000);
                if (idx < 0) continue;
                try {
                    if (info.size > 0) {
                        ByteBuffer buf = codec.getOutputBuffer(idx);
                        buf.position(info.offset).limit(info.offset + info.size);
                        boolean config = (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0;
                        boolean key = (info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0;
                        sink.onPacket(buf, info.presentationTimeUs, config, key);
                    }
                } finally {
                    codec.releaseOutputBuffer(idx, false);
                }
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break;
            }
        } catch (Exception e) {
            if (running) sink.onError(e);
        }
    }

    void release() {
        running = false;
        try { drainThread.join(1000); } catch (InterruptedException ignored) { }
        try { codec.stop(); } catch (Exception ignored) { }
        codec.release();
        input.release();
    }

    /** Largest size <= the request that this device's encoder accepts (keeps aspect, multiple of 16). */
    static int[] fitSize(String mime, int w, int h) {
        MediaCodecInfo.VideoCapabilities caps = null;
        for (MediaCodecInfo ci : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (!ci.isEncoder()) continue;
            for (String t : ci.getSupportedTypes()) {
                if (t.equalsIgnoreCase(mime)) { caps = ci.getCapabilitiesForType(t).getVideoCapabilities(); break; }
            }
            if (caps != null) break;
        }
        double scale = 1.0;
        for (int i = 0; i < 40; i++) {
            int ww = Math.max(16, (int) (w * scale) / 16 * 16);
            int hh = Math.max(16, (int) (h * scale) / 16 * 16);
            if (caps == null || caps.isSizeSupported(ww, hh)) return new int[] {ww, hh};
            scale *= 0.92;
        }
        return new int[] {1280, 720};
    }
}
