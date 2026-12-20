package com.bwetek.kira;

import android.Manifest;
import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;

import java.util.ArrayList;

/**
 * KIRA t'écoute sans bouton : elle ne réagit que si tu commences par « Kira » (ou pendant quelques secondes après
 * une de ses réponses). Le reste de ce qu'elle entend est jeté sur place : rien n'est enregistré ni envoyé au serveur.
 * Android impose une notification permanente tant que le micro est ouvert.
 */
public final class ListenService extends Service {
    private static final int NOTIFICATION_ID = 2;

    private final Handler main = new Handler(Looper.getMainLooper());
    private Prefs prefs;
    private Announcer announcer;
    private SpeechRecognizer recognizer;
    private boolean running;
    private boolean busy;
    private long openUntil;
    private int failures;

    /** Faux si Android refuse (14+ : pas de micro lancé depuis l'arrière-plan, ex. juste après le démarrage du téléphone). */
    static boolean start(Context context) {
        try {
            context.startForegroundService(new Intent(context, ListenService.class));
            return true;
        } catch (RuntimeException e) {
            return false;
        }
    }

    static void stop(Context context) {
        context.stopService(new Intent(context, ListenService.class));
    }

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = new Prefs(this);
        announcer = new Announcer(this);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED || !prefs.listen() || prefs.paused()) {
            stopSelf();
            return START_NOT_STICKY;
        }
        try {
            Notification n = notification("Je t'écoute : dis « Kira… »");
            if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            else startForeground(NOTIFICATION_ID, n);
        } catch (RuntimeException e) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!running) {
            running = true;
            main.post(this::listenOnce);
        }
        return START_STICKY;
    }

    private Notification notification(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, ChatActivity.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, Announcer.CH_SERVICE)
                .setSmallIcon(R.drawable.ic_kira).setContentTitle("KIRA").setContentText(text)
                .setOngoing(true).setContentIntent(open).build();
    }

    private void status(String text) {
        ((android.app.NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE)).notify(NOTIFICATION_ID, notification(text));
    }

    private void again(long delayMs) {
        if (running) main.postDelayed(this::listenOnce, delayMs);
    }

    private void listenOnce() {
        if (!running) return;
        if (!prefs.listen() || prefs.paused() || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopSelf();
            return;
        }
        if (busy || announcer.speaking()) {  // elle ne s'écoute pas elle-même, ni pendant qu'elle réfléchit
            again(700);
            return;
        }
        if (recognizer == null) {
            if (!SpeechRecognizer.isRecognitionAvailable(this)) {
                status("Reconnaissance vocale indisponible sur ce téléphone.");
                stopSelf();
                return;
            }
            recognizer = SpeechRecognizer.createSpeechRecognizer(this);
            recognizer.setRecognitionListener(new Listener());
        }
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR");
        i.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true);  // sur le téléphone quand le pack de langue est installé
        i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
        try {
            recognizer.startListening(i);
        } catch (RuntimeException e) {
            again(2000);
        }
    }

    private final class Listener implements RecognitionListener {
        @Override public void onReadyForSpeech(Bundle p) {}
        @Override public void onBeginningOfSpeech() {}
        @Override public void onRmsChanged(float v) {}
        @Override public void onBufferReceived(byte[] b) {}
        @Override public void onEndOfSpeech() {}
        @Override public void onEvent(int t, Bundle p) {}
        @Override public void onPartialResults(Bundle p) {}

        @Override
        public void onResults(Bundle results) {
            failures = 0;
            ArrayList<String> r = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            if (r != null && !r.isEmpty()) handle(r.get(0));
            again(200);
        }

        @Override
        public void onError(int error) {
            if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                stopSelf();
                return;
            }
            boolean silence = error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT;
            failures = silence ? 0 : failures + 1;
            again(silence ? 200 : Math.min(30_000, 1500L * failures));  // en cas de vraie panne, on espace les essais
        }
    }

    private void handle(String heard) {
        long now = System.currentTimeMillis();
        Wake.Result w = Wake.interpret(heard, now, openUntil, prefs.greet());
        if (w.stop) {
            announcer.stop();
            return;
        }
        if (w.greeting) {
            openUntil = now + Wake.WINDOW_MS;
            announcer.say("Oui ?");
            return;
        }
        if (!w.accepted()) return;  // pas pour moi : jeté
        if (!prefs.paired()) {
            announcer.say("Ce téléphone n'est pas appairé.");
            return;
        }
        busy = true;
        Transcript.add("Toi", w.command);
        status("Je réfléchis…");
        final String server = prefs.server();
        final String token = prefs.token();
        final String conversation = prefs.conversation();
        new Thread(() -> {
            try {
                Api.Reply reply = Api.chat(server, token, w.command, conversation);
                main.post(() -> {
                    if (!reply.conversationId.isEmpty()) prefs.setConversation(reply.conversationId);
                    Transcript.add("KIRA", reply.text);
                    String spoken = SpeechText.clean(reply.text);
                    if (prefs.voice()) announcer.say(spoken);
                    openUntil = System.currentTimeMillis() + Wake.WINDOW_MS + spoken.length() * 70L;  // le temps de me laisser parler
                    status("Je t'écoute : dis « Kira… »");
                    busy = false;
                });
            } catch (Api.Refused e) {
                main.post(() -> {
                    prefs.clearPairing();
                    Transcript.add("KIRA", "Le serveur a refusé ce téléphone : appaire-le de nouveau dans les réglages.");
                    busy = false;
                    stopSelf();
                });
            } catch (Exception e) {
                main.post(() -> {
                    Transcript.add("KIRA", "Pas de réponse (" + e.getMessage() + "). Tailscale est-il actif et le PC allumé ?");
                    if (prefs.voice()) announcer.say("Je n'arrive pas à joindre le serveur.");
                    status("Je t'écoute : dis « Kira… »");
                    busy = false;
                });
            }
        }, "kira-listen-chat").start();
    }

    @Override
    public void onDestroy() {
        running = false;
        main.removeCallbacksAndMessages(null);
        if (recognizer != null) recognizer.destroy();
        if (announcer != null) announcer.shutdown();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
