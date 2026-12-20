package com.bwetek.kira;

/** Prépare une réponse écrite pour la voix (sans dépendance Android, testé sur le PC) : même idée que web/avatar-text.js. */
final class SpeechText {
    static final int MAX_CHARS = 600;

    private SpeechText() {}

    static String clean(String markdown) {
        if (markdown == null) return "";
        String t = markdown;
        boolean hadCode = t.contains("```");
        t = t.replaceAll("(?s)```.*?```", " ");
        t = t.replaceAll("(?s)\\$\\$.*?\\$\\$", " ");
        t = t.replaceAll("`([^`]*)`", "$1");
        t = t.replaceAll("!?\\[([^\\]]*)\\]\\([^)]*\\)", "$1");
        t = t.replaceAll("https?://\\S+", " ");
        t = t.replaceAll("(?m)^\\s*\\|.*\\|\\s*$", " ");
        t = t.replaceAll("(?m)^\\s{0,3}#{1,6}\\s*", "");
        t = t.replaceAll("(?m)^\\s*[-*+]\\s+", "");
        t = t.replaceAll("[*_~>]+", "");
        t = t.replaceAll("\\s+", " ").trim();
        boolean cut = t.length() > MAX_CHARS;
        if (cut) {
            String head = t.substring(0, MAX_CHARS);
            int end = Math.max(head.lastIndexOf(". "), Math.max(head.lastIndexOf("? "), head.lastIndexOf("! ")));
            t = end > MAX_CHARS / 3 ? head.substring(0, end + 1) : head;
        }
        if (hadCode) t += " Le code est écrit à l'écran.";
        else if (cut) t += " La suite est écrite à l'écran.";
        return t.trim();
    }
}
