package com.bwetek.kira;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;

import org.json.JSONException;

import java.io.IOException;
import java.util.Calendar;
import java.util.List;

/** Présence permanente de KIRA sur le téléphone : relève la boîte d'envoi du serveur et annonce ce qui arrive. */
public final class AstralService extends Service {
    private static final long POLL_MS = 20_000;
    private static final long MAX_BACKOFF_MS = 5 * 60_000;

    private volatile boolean running;
    private Thread worker;
    private Announcer announcer;
    private Prefs prefs;

    static void start(Context context) {
        context.startForegroundService(new Intent(context, AstralService.class));
    }

    static void stop(Context context) {
        context.stopService(new Intent(context, AstralService.class));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        prefs = new Prefs(this);
        if (announcer == null) announcer = new Announcer(this);
        startForeground(1, announcer.serviceNotification(prefs.status()), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        if (!running) {
            running = true;
            worker = new Thread(this::loop, "kira-astral");
            worker.start();
        }
        return START_STICKY;
    }

    private void loop() {
        long wait = POLL_MS;
        while (running) {
            if (!prefs.paired()) {
                status("Pas appairé : ouvre l'application.");
                break;
            }
            if (prefs.paused()) {
                status("En pause.");
                wait = POLL_MS;
            } else {
                try {
                    List<Inbox.Message> messages = Api.fetch(prefs.server(), prefs.token());
                    int hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
                    for (Inbox.Message m : messages) {
                        announcer.announce(m, Policy.shouldSpeak(m.level, hour, prefs.quiet(), prefs.voice()));
                    }
                    status("Connectée au serveur.");
                    wait = POLL_MS;
                } catch (Api.Refused e) {
                    prefs.clearPairing();  // jeton révoqué : il faut appairer de nouveau
                    status("Appareil retiré par le serveur : appaire-le de nouveau.");
                    break;
                } catch (IOException | JSONException e) {
                    status("Serveur injoignable, nouvel essai bientôt.");
                    wait = Math.min(MAX_BACKOFF_MS, wait * 2);  // jamais bloquée par une coupure : on réessaie, de plus en plus rarement
                }
            }
            try {
                Thread.sleep(wait);
            } catch (InterruptedException e) {
                break;
            }
        }
        if (running) stopSelf();
    }

    private void status(String text) {
        if (text.equals(prefs.status())) return;
        prefs.setStatus(text);
        announcer.updateService(text);
    }

    @Override
    public void onDestroy() {
        running = false;
        if (worker != null) worker.interrupt();
        if (announcer != null) announcer.shutdown();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
