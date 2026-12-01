package com.questcast.app;

import android.graphics.SurfaceTexture;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLExt;
import android.opengl.EGLSurface;
import android.opengl.GLES11Ext;
import android.opengl.GLES20;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;
import android.view.Surface;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.concurrent.CountDownLatch;

/**
 * Receives the compositor's frames in a SurfaceTexture and, while an encoder is attached,
 * draws the requested crop of them (scaled) into the encoder's input surface.
 * Everything GL happens on one dedicated thread.
 */
final class GlCapture implements SurfaceTexture.OnFrameAvailableListener {
    private static final String TAG = "QuestCast";
    private static final int EGL_RECORDABLE_ANDROID = 0x3142;

    private static final String VS =
            "attribute vec2 aPos;\n" +
            "uniform mat4 uTexM;\n" +
            "uniform vec4 uCrop;\n" +           // x, y, w, h in image space (top-left origin)
            "varying vec2 vTex;\n" +
            "void main() {\n" +
            "  vec2 a = aPos * 0.5 + 0.5;\n" +  // 0..1, bottom-left origin
            "  vec2 img = vec2(uCrop.x + a.x * uCrop.z, uCrop.y + (1.0 - a.y) * uCrop.w);\n" +
            "  vTex = (uTexM * vec4(img.x, 1.0 - img.y, 0.0, 1.0)).xy;\n" +
            "  gl_Position = vec4(aPos, 0.0, 1.0);\n" +
            "}\n";
    private static final String FS =
            "#extension GL_OES_EGL_image_external : require\n" +
            "precision mediump float;\n" +
            "varying vec2 vTex;\n" +
            "uniform samplerExternalOES sTex;\n" +
            "void main() { gl_FragColor = texture2D(sTex, vTex); }\n";

    final int captureWidth, captureHeight;
    private final HandlerThread thread = new HandlerThread("gl-capture");
    private Handler handler;
    private EGLDisplay display;
    private EGLContext context;
    private EGLConfig config;
    private EGLSurface pbuffer;
    private SurfaceTexture texture;
    private Surface surface;
    private int program, oesTex, locPos, locTexM, locCrop;
    private final float[] texMatrix = new float[16];
    private final FloatBuffer quad = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer();

    private Encoder encoder;
    private EGLSurface encoderSurface = EGL14.EGL_NO_SURFACE;
    private float[] crop = {0, 0, 1, 1};
    private long frames;

    GlCapture(int w, int h) {
        captureWidth = w;
        captureHeight = h;
        quad.put(new float[] {-1, -1, 1, -1, -1, 1, 1, 1}).position(0);
        thread.start();
        handler = new Handler(thread.getLooper());
        runSync(this::initGl);
    }

    /** Surface for MediaProjection.createVirtualDisplay(). */
    Surface surface() { return surface; }

    long frameCount() { return frames; }

    private void runSync(Runnable r) {
        CountDownLatch done = new CountDownLatch(1);
        handler.post(() -> { try { r.run(); } finally { done.countDown(); } });
        try { done.await(); } catch (InterruptedException ignored) { }
    }

    private void initGl() {
        display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
        int[] v = new int[2];
        EGL14.eglInitialize(display, v, 0, v, 1);
        int[] attrs = {
                EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
                EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT | EGL14.EGL_PBUFFER_BIT,
                EGL_RECORDABLE_ANDROID, 1,
                EGL14.EGL_NONE};
        EGLConfig[] configs = new EGLConfig[1];
        int[] n = new int[1];
        EGL14.eglChooseConfig(display, attrs, 0, configs, 0, 1, n, 0);
        config = configs[0];
        context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT,
                new int[] {EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE}, 0);
        pbuffer = EGL14.eglCreatePbufferSurface(display, config,
                new int[] {EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE}, 0);
        EGL14.eglMakeCurrent(display, pbuffer, pbuffer, context);

        program = link(compile(GLES20.GL_VERTEX_SHADER, VS), compile(GLES20.GL_FRAGMENT_SHADER, FS));
        locPos = GLES20.glGetAttribLocation(program, "aPos");
        locTexM = GLES20.glGetUniformLocation(program, "uTexM");
        locCrop = GLES20.glGetUniformLocation(program, "uCrop");

        int[] tex = new int[1];
        GLES20.glGenTextures(1, tex, 0);
        oesTex = tex[0];
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex);
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR);
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR);
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE);
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE);

        texture = new SurfaceTexture(oesTex);
        texture.setDefaultBufferSize(captureWidth, captureHeight);
        texture.setOnFrameAvailableListener(this, handler);
        surface = new Surface(texture);
    }

    private static int compile(int type, String src) {
        int s = GLES20.glCreateShader(type);
        GLES20.glShaderSource(s, src);
        GLES20.glCompileShader(s);
        int[] ok = new int[1];
        GLES20.glGetShaderiv(s, GLES20.GL_COMPILE_STATUS, ok, 0);
        if (ok[0] == 0) throw new RuntimeException("shader: " + GLES20.glGetShaderInfoLog(s));
        return s;
    }

    private static int link(int vs, int fs) {
        int p = GLES20.glCreateProgram();
        GLES20.glAttachShader(p, vs);
        GLES20.glAttachShader(p, fs);
        GLES20.glLinkProgram(p);
        int[] ok = new int[1];
        GLES20.glGetProgramiv(p, GLES20.GL_LINK_STATUS, ok, 0);
        if (ok[0] == 0) throw new RuntimeException("program: " + GLES20.glGetProgramInfoLog(p));
        return p;
    }

    /** Attach (or with null, detach) the encoder that frames are drawn into. */
    void setEncoder(Encoder enc, float[] cropRect) {
        runSync(() -> {
            if (encoderSurface != EGL14.EGL_NO_SURFACE) {
                EGL14.eglMakeCurrent(display, pbuffer, pbuffer, context);
                EGL14.eglDestroySurface(display, encoderSurface);
                encoderSurface = EGL14.EGL_NO_SURFACE;
            }
            encoder = enc;
            if (cropRect != null) crop = cropRect.clone();
            if (enc != null) {
                encoderSurface = EGL14.eglCreateWindowSurface(display, config, enc.inputSurface(),
                        new int[] {EGL14.EGL_NONE}, 0);
            }
        });
    }

    @Override
    public void onFrameAvailable(SurfaceTexture st) {
        texture.updateTexImage();
        if (frames++ == 0) Log.i(TAG, "first captured frame (buffer " + captureWidth + "x" + captureHeight + ")");
        if (encoderSurface == EGL14.EGL_NO_SURFACE) return;
        texture.getTransformMatrix(texMatrix);
        EGL14.eglMakeCurrent(display, encoderSurface, encoderSurface, context);
        GLES20.glViewport(0, 0, encoder.width, encoder.height);
        GLES20.glUseProgram(program);
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0);
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex);
        GLES20.glUniformMatrix4fv(locTexM, 1, false, texMatrix, 0);
        GLES20.glUniform4f(locCrop, crop[0], crop[1], crop[2], crop[3]);
        GLES20.glEnableVertexAttribArray(locPos);
        GLES20.glVertexAttribPointer(locPos, 2, GLES20.GL_FLOAT, false, 0, quad);
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4);
        EGLExt.eglPresentationTimeANDROID(display, encoderSurface, texture.getTimestamp());
        EGL14.eglSwapBuffers(display, encoderSurface);
    }

    void release() {
        runSync(() -> {
            if (encoderSurface != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, encoderSurface);
            texture.release();
            surface.release();
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT);
            EGL14.eglDestroySurface(display, pbuffer);
            EGL14.eglDestroyContext(display, context);
            EGL14.eglTerminate(display);
        });
        thread.quitSafely();
    }
}
