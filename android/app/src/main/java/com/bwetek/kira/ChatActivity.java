package com.bwetek.kira;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.text.InputType;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;

/**
 * Parler à KIRA depuis le téléphone : un gros bouton « Parler » (reconnaissance vocale d'Android, en français), une zone
 * pour écrire si tu préfères, et la réponse est lue à voix haute avec la voix du téléphone. Même agent et même mémoire
 * que sur le PC (le serveur tourne chez toi, joint par Tailscale).
 */
public final class ChatActivity extends Activity {
    private static final int REQ_MIC = 7;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Prefs prefs;
    private Announcer announcer;
    private SpeechRecognizer recognizer;
    private TextView log;
    private TextView state;
    private ScrollView scroll;
    private EditText input;
    private Button talk;
    private boolean listening;
    private boolean busy;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = new Prefs(this);
        announcer = new Announcer(this);
        buildScreen();
        if (SpeechRecognizer.isRecognitionAvailable(this)) {
            recognizer = SpeechRecognizer.createSpeechRecognizer(this);
            recognizer.setRecognitionListener(new Listener());
        } else {
            talk.setEnabled(false);
            setState("La reconnaissance vocale n'est pas disponible sur ce téléphone : écris ton message.");
        }
        if (!prefs.paired()) setState("Ce téléphone n'est pas appairé : ouvre les réglages.");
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
            log.setText("");
            setState("Nouvelle discussion.");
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

        talk = new Button(this);
        talk.setText("Parler à KIRA");
        talk.setTextSize(20);
        talk.setOnClickListener(v -> toggleListening());
        root.addView(talk, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, (int) (72 * getResources().getDisplayMetrics().density)));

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

    private void setState(String s) {
        state.setText(s);
    }

    private void append(String who, String text) {
        log.append((log.length() == 0 ? "" : "\n\n") + who + " : " + text);
        scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
    }

    // -- voix -> texte --------------------------------------------------------------------------------------------
    private void toggleListening() {
        if (listening) {
            recognizer.stopListening();
            return;
        }
        if (busy) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, REQ_MIC);
            return;
        }
        announcer.stop();  // elle se tait quand tu veux parler
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR");
        i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        listening = true;
        talk.setText("Je t'écoute… (touche pour finir)");
        setState("J'écoute.");
        recognizer.startListening(i);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == REQ_MIC) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) toggleListening();
            else setState("Sans accès au micro, je ne peux pas t'écouter : tu peux écrire.");
        }
    }

    private final class Listener implements RecognitionListener {
        @Override public void onReadyForSpeech(Bundle p) {}
        @Override public void onBeginningOfSpeech() {}
        @Override public void onRmsChanged(float v) {}
        @Override public void onBufferReceived(byte[] b) {}
        @Override public void onEndOfSpeech() {}
        @Override public void onEvent(int t, Bundle p) {}

        @Override
        public void onPartialResults(Bundle partial) {
            ArrayList<String> r = partial.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            if (r != null && !r.isEmpty()) setState("« " + r.get(0) + " »");
        }

        @Override
        public void onResults(Bundle results) {
            listening = false;
            talk.setText("Parler à KIRA");
            ArrayList<String> r = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            if (r == null || r.isEmpty() || r.get(0).trim().isEmpty()) {
                setState("Je n'ai rien entendu.");
                return;
            }
            send(r.get(0).trim());
        }

        @Override
        public void onError(int error) {
            listening = false;
            talk.setText("Parler à KIRA");
            setState(error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
                    ? "Je n'ai rien entendu." : "Écoute impossible (code " + error + "). Tu peux écrire.");
        }
    }

    // -- texte -> KIRA -> voix --------------------------------------------------------------------------------------
    private void sendTyped() {
        String text = input.getText().toString().trim();
        if (text.isEmpty()) return;
        input.setText("");
        send(text);
    }

    private void send(String text) {
        if (busy) {
            setState("Une seconde : je réponds encore à ta dernière question.");
            return;
        }
        if (!prefs.paired()) {
            setState("Ce téléphone n'est pas appairé : ouvre les réglages.");
            return;
        }
        busy = true;
        append("Toi", text);
        setState("KIRA réfléchit…");
        final String server = prefs.server();
        final String token = prefs.token();
        final String conversation = prefs.conversation();
        new Thread(() -> {
            try {
                Api.Reply reply = Api.chat(server, token, text, conversation);
                ui.post(() -> {
                    if (!reply.conversationId.isEmpty()) prefs.setConversation(reply.conversationId);
                    append("KIRA", reply.text);
                    setState("");
                    if (prefs.voice()) announcer.say(SpeechText.clean(reply.text));
                    busy = false;
                });
            } catch (Api.Refused e) {
                ui.post(() -> {
                    prefs.clearPairing();
                    setState("Le serveur a refusé ce téléphone : appaire-le de nouveau (réglages).");
                    busy = false;
                });
            } catch (Exception e) {
                ui.post(() -> {
                    setState("Pas de réponse : " + e.getMessage() + " (Tailscale est-il actif et le PC allumé ?)");
                    busy = false;
                });
            }
        }, "kira-chat").start();
    }

    @Override
    protected void onDestroy() {
        if (recognizer != null) recognizer.destroy();
        if (announcer != null) announcer.shutdown();
        super.onDestroy();
    }
}
