package com.bwetek.kira;

import java.util.ArrayList;

/** Les derniers échanges, en mémoire : le service d'écoute les écrit, l'écran de discussion les affiche. */
final class Transcript {
    private static final ArrayList<String> LINES = new ArrayList<>();

    private Transcript() {}

    static synchronized void add(String who, String text) {
        LINES.add(who + " : " + text);
        while (LINES.size() > 60) LINES.remove(0);
    }

    static synchronized String text() {
        return String.join("\n\n", LINES);
    }

    static synchronized void clear() {
        LINES.clear();
    }
}
