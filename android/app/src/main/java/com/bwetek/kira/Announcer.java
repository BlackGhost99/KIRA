package com.bwetek.kira;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.speech.tts.TextToSpeech;

import java.util.ArrayDeque;
import java.util.Locale;

/** Annonce un message : notification Android, et voix du téléphone (français si disponible). */
final class Announcer implements TextToSpeech.OnInitListener {
    static final String CH_SERVICE = "kira_service";
    static final String CH_URGENT = "kira_urgent";
    static final String CH_USEFUL = "kira_useful";

    private final Context context;
    private final NotificationManager nm;
    private final TextToSpeech tts;
    private final ArrayDeque<String> waiting = new ArrayDeque<>();
    private boolean ready;

    Announcer(Context context) {
        this.context = context.getApplicationContext();
        this.nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        createChannels();
        this.tts = new TextToSpeech(this.context, this);
    }

    private void createChannels() {
        nm.createNotificationChannel(new NotificationChannel(CH_SERVICE, context.getString(R.string.channel_service), NotificationManager.IMPORTANCE_MIN));
        nm.createNotificationChannel(new NotificationChannel(CH_URGENT, context.getString(R.string.channel_urgent), NotificationManager.IMPORTANCE_HIGH));
        nm.createNotificationChannel(new NotificationChannel(CH_USEFUL, context.getString(R.string.channel_useful), NotificationManager.IMPORTANCE_DEFAULT));
    }

    Notification serviceNotification(String text) {
        return new Notification.Builder(context, CH_SERVICE)
                .setSmallIcon(R.drawable.ic_kira).setContentTitle("KIRA").setContentText(text)
                .setOngoing(true).setContentIntent(openApp()).build();
    }

    void updateService(String text) {
        nm.notify(1, serviceNotification(text));
    }

    void announce(Inbox.Message m, boolean speak) {
        String channel = "urgent".equals(m.level) ? CH_URGENT : CH_USEFUL;
        Notification n = new Notification.Builder(context, channel)
                .setSmallIcon(R.drawable.ic_kira).setContentTitle(m.title)
                .setContentText(m.body.isEmpty() ? null : m.body)
                .setStyle(new Notification.BigTextStyle().bigText(m.body.isEmpty() ? m.title : m.body))
                .setAutoCancel(true).setContentIntent(openApp()).build();
        nm.notify((int) (1000 + (m.id % 100000)), n);
        if (speak) say(Policy.spokenText(m.title, m.body));
    }

    /** Notification à toucher (sans voix) : sert quand Android refuse de rouvrir le micro seul après un redémarrage. */
    static void tapToResume(Context context, String title, String text) {
        NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        manager.createNotificationChannel(new NotificationChannel(CH_URGENT, context.getString(R.string.channel_urgent), NotificationManager.IMPORTANCE_HIGH));
        PendingIntent open = PendingIntent.getActivity(context, 0, new Intent(context, ChatActivity.class), PendingIntent.FLAG_IMMUTABLE);
        manager.notify(3, new Notification.Builder(context, CH_URGENT).setSmallIcon(R.drawable.ic_kira)
                .setContentTitle(title).setContentText(text).setAutoCancel(true).setContentIntent(open).build());
    }

    synchronized void say(String text) {
        if (ready) tts.speak(text, TextToSpeech.QUEUE_ADD, null, "kira");
        else waiting.add(text);  // la voix s'initialise un instant après le démarrage
    }

    @Override
    public synchronized void onInit(int status) {
        if (status != TextToSpeech.SUCCESS) return;
        int fr = tts.setLanguage(Locale.FRENCH);
        if (fr == TextToSpeech.LANG_MISSING_DATA || fr == TextToSpeech.LANG_NOT_SUPPORTED) tts.setLanguage(Locale.getDefault());
        ready = true;
        while (!waiting.isEmpty()) tts.speak(waiting.poll(), TextToSpeech.QUEUE_ADD, null, "kira");
    }

    synchronized void stop() {
        waiting.clear();
        if (ready) tts.stop();
    }

    boolean speaking() {
        return ready && tts.isSpeaking();
    }

    void shutdown() {
        tts.shutdown();
    }

    private PendingIntent openApp() {
        return PendingIntent.getActivity(context, 0, new Intent(context, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
    }
}
