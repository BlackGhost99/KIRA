package com.bwetek.kira;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Relance la présence de KIRA quand le téléphone démarre, si l'appareil est appairé et non mis en pause. */
public final class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) return;
        Prefs prefs = new Prefs(context);
        if (prefs.paired() && !prefs.paused()) AstralService.start(context);
    }
}
