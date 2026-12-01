package com.questcast.app;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.Locale;

/** English / Russian. Defaults to the headset's language; the EN/RU button overrides it. */
final class Lang {
    private static final String PREFS = "questcast", KEY = "lang";

    private Lang() { }

    static boolean ru(Context c) {
        String v = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "");
        if (v.isEmpty()) v = Locale.getDefault().getLanguage();
        return "ru".equals(v);
    }

    static void set(Context c, String code) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        p.edit().putString(KEY, code).apply();
    }

    static String t(Context c, String en, String ru) {
        return ru(c) ? ru : en;
    }
}
