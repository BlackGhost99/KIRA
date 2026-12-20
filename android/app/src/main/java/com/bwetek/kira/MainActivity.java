package com.bwetek.kira;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

/**
 * Écran de réglage : KIRA n'a pas de fenêtre de discussion, ici on appaire le téléphone et on règle la voix.
 * L'écran est construit en code (aucune bibliothèque d'interface) pour rester minimal.
 */
public final class MainActivity extends Activity {
    static final String EXTRA_SETTINGS = "settings";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Prefs prefs;
    private TextView status;
    private LinearLayout pairingBox;
    private LinearLayout settingsBox;
    private EditText server;
    private EditText code;
    private EditText quiet;
    private Announcer announcer;

    private final Runnable refresh = new Runnable() {
        @Override
        public void run() {
            status.setText(prefs.status());
            pairingBox.setVisibility(prefs.paired() ? View.GONE : View.VISIBLE);
            settingsBox.setVisibility(prefs.paired() ? View.VISIBLE : View.GONE);
            ui.postDelayed(this, 3000);
        }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = new Prefs(this);
        if (prefs.paired() && !getIntent().getBooleanExtra(EXTRA_SETTINGS, false)) {
            // Appairé : l'icône ouvre directement la discussion ; les réglages restent un bouton plus loin.
            startActivity(new Intent(this, ChatActivity.class));
            if (!prefs.paused()) AstralService.start(this);
            finish();
            return;
        }
        buildScreen();
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        if (prefs.paired() && !prefs.paused()) AstralService.start(this);
    }

    private TextView text(String s, int sp, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        if (bold) t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        t.setPadding(0, 12, 0, 12);
        return t;
    }

    private Button button(String label, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setOnClickListener(l);
        return b;
    }

    private void buildScreen() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        root.setPadding(pad, pad, pad, pad);

        root.addView(text("KIRA", 28, true));
        root.addView(text("Je reste en arrière-plan et je te parle quand j'ai quelque chose à te dire. "
                + "Tu me parles sans toucher l'écran : dis « Kira, … ». Ici, on m'appaire et on règle ma voix.", 15, false));
        status = text(prefs.status(), 16, true);
        root.addView(status);

        pairingBox = new LinearLayout(this);
        pairingBox.setOrientation(LinearLayout.VERTICAL);
        server = new EditText(this);
        server.setHint("Adresse du serveur, ex. 192.168.1.20:8765");
        server.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(prefs.server());
        code = new EditText(this);
        code.setHint("Code d'appairage (XXXX-XXXX)");
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        pairingBox.addView(text("Sur ton PC : python scripts/kira_local.py pair-code", 14, false));
        pairingBox.addView(server);
        pairingBox.addView(code);
        pairingBox.addView(button("Appairer ce téléphone", v -> pair()));
        root.addView(pairingBox);

        settingsBox = new LinearLayout(this);
        settingsBox.setOrientation(LinearLayout.VERTICAL);
        Switch voice = new Switch(this);
        voice.setText("Voix (urgent et utile)");
        voice.setChecked(prefs.voice());
        voice.setOnCheckedChangeListener((b, on) -> prefs.setVoice(on));
        Switch pause = new Switch(this);
        pause.setText("Pause : je me tais");
        pause.setChecked(prefs.paused());
        pause.setOnCheckedChangeListener((b, on) -> {
            prefs.setPaused(on);
            if (on) {
                AstralService.stop(this);
                ListenService.stop(this);
            } else {
                AstralService.start(this);
                ListenService.start(this);
            }
        });
        quiet = new EditText(this);
        quiet.setHint("Heures calmes, ex. 22-7 (sans voix)");
        quiet.setText(prefs.quiet());
        settingsBox.addView(button("Voir la discussion", v -> startActivity(new Intent(this, ChatActivity.class))));
        Switch listen = new Switch(this);
        listen.setText("Écoute mains libres : dis « Kira… » (micro ouvert)");
        listen.setChecked(prefs.listen());
        listen.setOnCheckedChangeListener((b, on) -> {
            prefs.setListen(on);
            if (on) startActivity(new Intent(this, ChatActivity.class));  // demande le micro puis lance l'écoute
            else ListenService.stop(this);
        });
        settingsBox.addView(listen);
        Switch greet = new Switch(this);
        greet.setText("Répondre aussi à « bonjour », « salut »… (sans dire Kira)");
        greet.setChecked(prefs.greet());
        greet.setOnCheckedChangeListener((b, on) -> prefs.setGreet(on));
        settingsBox.addView(greet);
        settingsBox.addView(voice);
        settingsBox.addView(pause);
        settingsBox.addView(quiet);
        settingsBox.addView(button("Enregistrer les heures calmes", v -> {
            prefs.setQuiet(quiet.getText().toString().trim());
            toast(Policy.parseQuiet(prefs.quiet()) == null ? "Heures calmes désactivées." : "Heures calmes enregistrées.");
        }));
        settingsBox.addView(button("Annonce d'essai", v -> {
            if (announcer == null) announcer = new Announcer(this);
            announcer.announce(new Inbox.Message(1, "useful", "Bonjour Brice", "C'est KIRA. Si tu m'entends, la voix fonctionne."),
                    prefs.voice());
        }));
        settingsBox.addView(button("Réglages batterie (autoriser l'arrière-plan)",
                v -> startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))));
        settingsBox.addView(button("Retirer ce téléphone", v -> {
            AstralService.stop(this);
            prefs.clearPairing();
            prefs.setStatus("Pas encore appairé.");
        }));
        root.addView(settingsBox);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);
    }

    private void pair() {
        final String address = Api.normalize(server.getText().toString());
        final String pairingCode = code.getText().toString().trim();
        if (address.isEmpty() || pairingCode.isEmpty()) {
            toast("Renseigne l'adresse du serveur et le code.");
            return;
        }
        prefs.setStatus("Appairage en cours…");
        new Thread(() -> {
            try {
                String token = Api.pair(address, pairingCode, Build.MODEL == null ? "Téléphone" : Build.MODEL);
                prefs.setPairing(address, token);
                prefs.setStatus("Appairé. Connexion au serveur…");
                ui.post(() -> AstralService.start(this));
            } catch (Exception e) {
                prefs.setStatus("Appairage impossible : " + e.getMessage());
            }
        }, "kira-pair").start();
    }

    private void toast(String s) {
        android.widget.Toast.makeText(this, s, android.widget.Toast.LENGTH_SHORT).show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        ui.post(refresh);
    }

    @Override
    protected void onPause() {
        ui.removeCallbacks(refresh);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (announcer != null) announcer.shutdown();
        super.onDestroy();
    }
}
