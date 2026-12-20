package com.bwetek.kira;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * Ce que KIRA et toi vous êtes dit. On ne parle pas ici avec un bouton : le service d'écoute entend « Kira, … » tout seul
 * (voir {@link ListenService}). Cet écran affiche l'échange et permet d'écrire quand on ne peut pas parler.
 */
public final class ChatActivity extends Activity {
    private static final int REQ_MIC = 7;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Prefs prefs;
    private Announcer announcer;
    private TextView log;
    private TextView state;
    private ScrollView scroll;
    private EditText input;
    private boolean busy;
    private String shown = "";

    private final Runnable refresh = new Runnable() {
        @Override
        public void run() {
            String t = Transcript.text();
            if (!t.equals(shown)) {
                shown = t;
                log.setText(t);
                scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
            }
            ui.postDelayed(this, 1200);
        }
    };

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = new Prefs(this);
        announcer = new Announcer(this);
        buildScreen();
        startListening();
    }

    private void startListening() {
        if (!prefs.paired()) {
            state.setText("Ce téléphone n'est pas appairé : ouvre les réglages.");
            return;
        }
        if (!prefs.listen() || prefs.paused()) {
            state.setText(prefs.paused() ? "En pause : je me tais (réglages)." : "L'écoute est coupée (réglages). Tu peux écrire.");
            return;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, REQ_MIC);
            return;
        }
        ListenService.start(this);
        AstralService.start(this);
        state.setText("Je t'écoute : dis « Kira, … » sans toucher le téléphone.");
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code != REQ_MIC) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) startListening();
        else state.setText("Sans accès au micro, je ne peux pas t'écouter : tu peux écrire.");
    }

    private void buildScreen() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        root.setPadding(pad, pad, pad, pad);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        TextView title = new TextView(this);
        title.setText("KIRA");
        title.setTextSize(24);
        title.setTypeface(title.getTypeface(), Typeface.BOLD);
        bar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        bar.addView(smallButton("Nouvelle", v -> {
            prefs.setConversation("");
            Transcript.clear();
            state.setText("Nouvelle discussion.");
        }));
        bar.addView(smallButton("Réglages", v -> {
            Intent i = new Intent(this, MainActivity.class);
            i.putExtra(MainActivity.EXTRA_SETTINGS, true);
            startActivity(i);
        }));
        root.addView(bar);

        log = new TextView(this);
        log.setTextSize(16);
        log.setTextIsSelectable(true);
        log.setPadding(0, pad / 2, 0, pad / 2);
        scroll = new ScrollView(this);
        scroll.addView(log);
        root.addView(scroll, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        state = new TextView(this);
        state.setTextSize(14);
        state.setPadding(0, pad / 2, 0, pad / 2);
        root.addView(state);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        input = new EditText(this);
        input.setHint("Ou écris ici…");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        input.setImeOptions(EditorInfo.IME_ACTION_SEND);
        input.setOnEditorActionListener((v, action, e) -> {
            if (action == EditorInfo.IME_ACTION_SEND || (e != null && e.getKeyCode() == KeyEvent.KEYCODE_ENTER)) {
                sendTyped();
                return true;
            }
            return false;
        });
        row.addView(input, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        row.addView(smallButton("Envoyer", v -> sendTyped()));
        root.addView(row);
        setContentView(root);
    }

    private Button smallButton(String label, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setOnClickListener(l);
        return b;
    }

    private void sendTyped() {
        String text = input.getText().toString().trim();
        if (text.isEmpty() || busy) return;
        if (!prefs.paired()) {
            state.setText("Ce téléphone n'est pas appairé : ouvre les réglages.");
            return;
        }
        input.setText("");
        busy = true;
        Transcript.add("Toi", text);
        state.setText("KIRA réfléchit…");
        final String server = prefs.server();
        final String token = prefs.token();
        final String conversation = prefs.conversation();
        new Thread(() -> {
            try {
                Api.Reply reply = Api.chat(server, token, text, conversation);
                ui.post(() -> {
                    if (!reply.conversationId.isEmpty()) prefs.setConversation(reply.conversationId);
                    Transcript.add("KIRA", reply.text);
                    state.setText("Je t'écoute : dis « Kira, … » sans toucher le téléphone.");
                    if (prefs.voice()) announcer.say(SpeechText.clean(reply.text));
                    busy = false;
                });
            } catch (Api.Refused e) {
                ui.post(() -> {
                    prefs.clearPairing();
                    state.setText("Le serveur a refusé ce téléphone : appaire-le de nouveau (réglages).");
                    busy = false;
                });
            } catch (Exception e) {
                ui.post(() -> {
                    state.setText("Pas de réponse : " + e.getMessage() + " (Tailscale est-il actif et le PC allumé ?)");
                    busy = false;
                });
            }
        }, "kira-chat").start();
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
