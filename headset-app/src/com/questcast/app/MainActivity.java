package com.questcast.app;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The panel you see in the headset: shows the pairing code and sharing status. */
public class MainActivity extends Activity implements CaptureService.Listener {
    private static final int REQ_CAPTURE = 1;
    private static final int BG = 0xFF0F1220, CARD = 0xFF1A1F33, ACCENT = 0xFF4C6EF5,
            TEXT = 0xFFF1F3F9, MUTED = 0xFF98A1BC, GREEN = 0xFF2FBF71, RED = 0xFFE5484D;

    private TextView status, hint, info;
    private LinearLayout codeRow;
    private Button primary;
    private boolean askedOnce;

    private String t(String en, String ru) {
        return Lang.t(this, en, ru);
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(buildUi());
    }

    @Override
    protected void onResume() {
        super.onResume();
        CaptureService.setListener(this);
        onStatus();
        // Ask for permission right away the first time the app opens: one tap to start sharing.
        if (CaptureService.instance == null && !askedOnce) {
            askedOnce = true;
            requestCapture();
        }
    }

    @Override
    protected void onPause() {
        CaptureService.setListener(null);
        super.onPause();
    }

    private void requestCapture() {
        MediaProjectionManager mpm = getSystemService(MediaProjectionManager.class);
        startActivityForResult(mpm.createScreenCaptureIntent(), REQ_CAPTURE);
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        super.onActivityResult(req, result, data);
        if (req != REQ_CAPTURE) return;
        if (result == RESULT_OK && data != null) {
            Intent svc = new Intent(this, CaptureService.class);
            svc.putExtra("resultCode", result);
            svc.putExtra("data", data);
            startForegroundService(svc);
        }
        onStatus();
    }

    // ------------------------------------------------------------------ UI

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private GradientDrawable rounded(int color, float radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radiusDp));
        return g;
    }

    private TextView text(String s, float sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        if (bold) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        return t;
    }

    private Button langButton(String code) {
        boolean active = Lang.ru(this) == "ru".equals(code);
        Button b = new Button(this);
        b.setText(code.toUpperCase());
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setTextColor(active ? Color.WHITE : MUTED);
        GradientDrawable g = rounded(active ? 0xFF2F3A6B : 0x00000000, 10);
        g.setStroke(dp(1), active ? ACCENT : 0xFF2E3555);
        b.setBackground(g);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setPadding(dp(12), dp(4), dp(12), dp(4));
        b.setOnClickListener(v -> {
            Lang.set(this, code);
            setContentView(buildUi());     // rebuild every label in the new language
            onStatus();
        });
        return b;
    }

    private View buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER_HORIZONTAL);
        root.setBackgroundColor(BG);
        root.setPadding(dp(40), dp(28), dp(40), dp(28));

        LinearLayout title = new LinearLayout(this);
        title.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.mipmap.ic_launcher);
        title.addView(icon, new LinearLayout.LayoutParams(dp(44), dp(44)));
        TextView name = text("QuestCast", 28, TEXT, true);
        name.setPadding(dp(14), 0, 0, 0);
        title.addView(name);
        View spacer = new View(this);
        title.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1f));
        title.addView(langButton("en"), new LinearLayout.LayoutParams(dp(56), dp(38)));
        LinearLayout.LayoutParams ruLp = new LinearLayout.LayoutParams(dp(56), dp(38));
        ruLp.leftMargin = dp(8);
        title.addView(langButton("ru"), ruLp);
        root.addView(title, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setGravity(Gravity.CENTER_HORIZONTAL);
        card.setBackground(rounded(CARD, 24));
        card.setPadding(dp(32), dp(26), dp(32), dp(26));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        cardLp.topMargin = dp(22);
        root.addView(card, cardLp);

        hint = text("", 18, MUTED, false);
        card.addView(hint);

        codeRow = new LinearLayout(this);
        codeRow.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rowLp.topMargin = dp(16);
        rowLp.bottomMargin = dp(10);
        card.addView(codeRow, rowLp);

        status = text("", 18, MUTED, true);
        status.setPadding(dp(18), dp(8), dp(18), dp(8));
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        stLp.topMargin = dp(8);
        card.addView(status, stLp);

        info = text("", 15, MUTED, false);
        info.setPadding(0, dp(12), 0, 0);
        card.addView(info);

        primary = new Button(this);
        primary.setAllCaps(false);
        primary.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        primary.setTextColor(Color.WHITE);
        primary.setPadding(dp(36), dp(12), dp(36), dp(12));
        primary.setOnClickListener(v -> onPrimary());
        LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        btnLp.topMargin = dp(22);
        root.addView(primary, btnLp);

        TextView foot = text(t("On your PC: open QuestCast, pick this headset and type the code. Both must be on the same Wi-Fi.",
                "На ПК: откройте QuestCast, выберите этот шлем и введите код. Оба устройства должны быть в одной сети Wi-Fi."),
                14, MUTED, false);
        foot.setPadding(0, dp(18), 0, 0);
        root.addView(foot);
        return root;
    }

    private void showCode(String code) {
        codeRow.removeAllViews();
        for (char c : code.toCharArray()) {
            TextView d = text(String.valueOf(c), 54, TEXT, true);
            d.setBackground(rounded(0xFF252B45, 16));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(78), dp(96));
            lp.leftMargin = lp.rightMargin = dp(7);
            codeRow.addView(d, lp);
        }
    }

    private void setStatus(String s, int color) {
        status.setText(s);
        status.setTextColor(color);
        GradientDrawable g = rounded(0x00000000, 20);
        g.setStroke(dp(2), color);
        status.setBackground(g);
    }

    private void onPrimary() {
        if (CaptureService.instance != null) {
            startService(new Intent(this, CaptureService.class).setAction(CaptureService.ACTION_STOP));
        } else {
            requestCapture();
        }
    }

    @Override
    public void onStatus() {
        CaptureService svc = CaptureService.instance;
        if (svc == null) {
            hint.setText(t("Screen sharing is off", "Трансляция экрана выключена"));
            showCode("----");
            setStatus(t("Not sharing", "Не транслируется"), MUTED);
            info.setText(t("Tap Start and allow QuestCast to share your view.",
                    "Нажмите «Начать» и разрешите QuestCast транслировать изображение."));
            primary.setText(t("Start sharing", "Начать трансляцию"));
            primary.setBackground(rounded(ACCENT, 26));
            return;
        }
        String where = svc.ipAddress();
        info.setText(CaptureService.deviceName(this) + (where.isEmpty() ? "" : "   ·   " + where));
        primary.setText(t("Stop sharing", "Остановить трансляцию"));
        primary.setBackground(rounded(0xFF3A4060, 26));
        switch (svc.state) {
            case STREAMING:
                hint.setText(t("Connected", "Подключено"));
                showCode(svc.code);
                setStatus(t("Streaming to ", "Трансляция на ") + svc.clientName, GREEN);
                break;
            case ERROR:
                hint.setText(t("Something went wrong", "Что-то пошло не так"));
                showCode("----");
                setStatus(t("Couldn't start screen capture: ", "Не удалось начать захват экрана: ") + svc.error, RED);
                break;
            case WAITING:
                hint.setText(t("Enter this code on your PC", "Введите этот код на ПК"));
                showCode(svc.code);
                setStatus(t("Waiting for PC…", "Ожидание ПК…"), ACCENT);
                break;
            default:
                hint.setText(t("Starting…", "Запуск…"));
                showCode("----");
                setStatus(t("Starting…", "Запуск…"), MUTED);
        }
    }
}
