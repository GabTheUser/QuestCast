package com.questcast.app;

import org.json.JSONArray;
import org.json.JSONObject;

/** What the PC asked for. Parsed from the "config" object of hello/config messages. */
final class StreamConfig {
    float cropX = 0f, cropY = 0f, cropW = 1f, cropH = 1f;   // normalised, top-left origin
    int maxSize = 1920;
    int bitRate = 16_000_000;
    int maxFps = 60;
    String codec = "h264";

    static StreamConfig from(JSONObject o) {
        StreamConfig c = new StreamConfig();
        if (o == null) return c;
        JSONArray crop = o.optJSONArray("crop");
        if (crop != null && crop.length() == 4) {
            c.cropX = clamp((float) crop.optDouble(0, 0), 0, 1);
            c.cropY = clamp((float) crop.optDouble(1, 0), 0, 1);
            c.cropW = clamp((float) crop.optDouble(2, 1), 0.01f, 1 - c.cropX);
            c.cropH = clamp((float) crop.optDouble(3, 1), 0.01f, 1 - c.cropY);
        }
        c.maxSize = Math.max(0, o.optInt("maxSize", c.maxSize));
        c.bitRate = Math.max(500_000, Math.min(80_000_000, o.optInt("bitRate", c.bitRate)));
        c.maxFps = Math.max(10, Math.min(120, o.optInt("maxFps", c.maxFps)));
        String codec = o.optString("codec", c.codec);
        c.codec = "h265".equals(codec) ? "h265" : "h264";
        return c;
    }

    String mime() {
        return "h265".equals(codec) ? "video/hevc" : "video/avc";
    }

    int codecId() {
        return "h265".equals(codec) ? Proto.CODEC_H265 : Proto.CODEC_H264;
    }

    private static float clamp(float v, float lo, float hi) {
        return Math.max(lo, Math.min(hi, v));
    }
}
