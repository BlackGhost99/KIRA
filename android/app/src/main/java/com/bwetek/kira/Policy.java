package com.bwetek.kira;

/** Règles d'annonce, sans dépendance Android (testées sur le PC) : même logique que astral/kira_astral.py. */
final class Policy {
    static final int MAX_SPOKEN_CHARS = 400;

    private Policy() {}

    /** « 22-7 » -> {22, 7}. Renvoie null si désactivé ou illisible. */
    static int[] parseQuiet(String text) {
        if (text == null) return null;
        String[] parts = text.trim().split("-");
        if (parts.length != 2) return null;
        try {
            int start = Math.floorMod(Integer.parseInt(parts[0].trim()), 24);
            int end = Math.floorMod(Integer.parseInt(parts[1].trim()), 24);
            return start == end ? null : new int[] {start, end};
        } catch (NumberFormatException e) {
            return null;
        }
    }

    static boolean isQuiet(int hour, int[] quiet) {
        if (quiet == null) return false;
        return quiet[0] < quiet[1] ? (hour >= quiet[0] && hour < quiet[1]) : (hour >= quiet[0] || hour < quiet[1]);
    }

    /** « urgent » et « useful » sont dits à voix haute, jamais pendant les heures calmes ni si la voix est coupée. */
    static boolean shouldSpeak(String level, int hour, String quietText, boolean voiceOn) {
        boolean speaks = "urgent".equals(level) || "useful".equals(level);
        return voiceOn && speaks && !isQuiet(hour, parseQuiet(quietText));
    }

    static String spokenText(String title, String body) {
        String text = title == null ? "" : title;
        if (body != null && !body.isEmpty()) text += ". " + body;
        return text.length() > MAX_SPOKEN_CHARS ? text.substring(0, MAX_SPOKEN_CHARS) : text;
    }
}
