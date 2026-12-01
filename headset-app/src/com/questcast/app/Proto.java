package com.questcast.app;

/**
 * Wire protocol between the headset app and the PC app.
 *
 * Discovery (UDP {@link #DISCOVERY_PORT}): the PC broadcasts {@link #DISCOVER_MAGIC};
 * the headset answers with one JSON object:
 *   {"type":"questcast","name":"Quest 3","model":"Quest 3","port":50556,"version":"0.1","busy":false}
 *
 * Session (TCP {@link #STREAM_PORT}):
 *   PC -> headset  one JSON line: {"type":"hello","code":"1234","client":"PC name","config":{...}}
 *   headset -> PC  one JSON line: {"ok":true,"captureWidth":..,"captureHeight":..,"model":..}
 *                                 or {"ok":false,"error":"..."} and close
 *   then headset -> PC binary video, same framing as scrcpy:
 *     u32 codec id, then 12-byte headers: session packet (MSB set, u32 width, u32 height)
 *     or media packet (u64 pts|flags, u32 size) followed by the payload.
 *   PC -> headset may send more JSON lines: {"type":"config","config":{...}}
 *
 * config: {"crop":[x,y,w,h] (0..1, top-left origin), "maxSize":1920, "bitRate":16000000,
 *          "maxFps":60, "codec":"h264"|"h265"}
 */
final class Proto {
    static final int DISCOVERY_PORT = 50555;
    static final int STREAM_PORT = 50556;
    static final String DISCOVER_MAGIC = "QUESTCAST_DISCOVER";
    static final String VERSION = "1.0.0";

    static final int CODEC_H264 = 0x68323634;
    static final int CODEC_H265 = 0x68323635;

    static final long FLAG_SESSION = 1L << 63;
    static final long FLAG_CONFIG = 1L << 62;
    static final long FLAG_KEY = 1L << 61;

    private Proto() { }
}
