package com.bwetek.kira;

import android.content.Context;
import android.content.SharedPreferences;

/** Réglages de l'appareil. Le jeton reste dans l'espace privé de l'application (pas de sauvegarde cloud : allowBackup=false). */
final class Prefs {
    private final SharedPreferences sp;

    Prefs(Context context) {
        sp = context.getApplicationContext().getSharedPreferences("kira", Context.MODE_PRIVATE);
    }

    String server() { return sp.getString("server", ""); }
    String token() { return sp.getString("token", ""); }
    boolean paired() { return !server().isEmpty() && !token().isEmpty(); }
    boolean voice() { return sp.getBoolean("voice", true); }
    boolean listen() { return sp.getBoolean("listen", true); }
    void setListen(boolean on) { sp.edit().putBoolean("listen", on).apply(); }
    boolean greet() { return sp.getBoolean("greet", true); }
    void setGreet(boolean on) { sp.edit().putBoolean("greet", on).apply(); }
    boolean paused() { return sp.getBoolean("paused", false); }
    String quiet() { return sp.getString("quiet", "22-7"); }
    String status() { return sp.getString("status", "Pas encore appairé."); }

    String conversation() { return sp.getString("conversation", ""); }
    void setConversation(String id) { sp.edit().putString("conversation", id == null ? "" : id).apply(); }

    void setPairing(String server, String token) { sp.edit().putString("server", server).putString("token", token).apply(); }
    void clearPairing() { sp.edit().remove("token").apply(); }
    void setVoice(boolean on) { sp.edit().putBoolean("voice", on).apply(); }
    void setPaused(boolean on) { sp.edit().putBoolean("paused", on).apply(); }
    void setQuiet(String value) { sp.edit().putString("quiet", value).apply(); }
    void setStatus(String value) { sp.edit().putString("status", value).apply(); }
}
