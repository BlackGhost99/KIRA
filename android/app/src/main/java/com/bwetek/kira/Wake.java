package com.bwetek.kira;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Décide quoi faire d'une phrase entendue (sans dépendance Android, testé sur le PC) : KIRA ne réagit que si la phrase
 * commence par « Kira », ou pendant la fenêtre de conversation qui suit une de ses réponses. Tout le reste est ignoré.
 */
final class Wake {
    /** Après une réponse, tu peux enchaîner sans redire « Kira » pendant ce délai. */
    static final long WINDOW_MS = 25_000;

    private static final Pattern CALL = Pattern.compile(
            "^\\s*(?:(?:hey|salut|ok|dis|dit|bonjour|bonsoir|ohé)\\s+)?(?:kira|kyra|quira|kiara|keira|kirat|kiera|kirra)\\b[\\s,.!?:;\\-]*(.*)$",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE | Pattern.DOTALL);
    private static final Pattern STOP = Pattern.compile(
            "^\\s*(?:stop|tais-?toi|silence|arr[eê]te(?:-toi)?|chut)\\s*[.!]*\\s*$", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    /** {@code command} vide et {@code greeting} : on t'a appelée sans rien demander. */
    static final class Result {
        final String command;
        final boolean greeting;
        final boolean stop;

        Result(String command, boolean greeting, boolean stop) {
            this.command = command;
            this.greeting = greeting;
            this.stop = stop;
        }

        boolean accepted() {
            return !command.isEmpty();
        }
    }

    /** Une salutation seule (« bonjour », « salut tout le monde »…) : KIRA répond, sans qu'il faille dire son nom. */
    private static final Pattern GREETING = Pattern.compile(
            "^\\s*(?:bonjour|bonsoir|salut|coucou|hello|hey|hi)(?:\\s+(?:à tous|tout le monde|ça va))?\\s*[.!?]*\\s*$",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    private static final Result IGNORED = new Result("", false, false);

    private Wake() {}

    static Result interpret(String heard, long now, long openUntil) {
        return interpret(heard, now, openUntil, false);
    }

    static Result interpret(String heard, long now, long openUntil, boolean answerGreetings) {
        if (heard == null || heard.trim().isEmpty()) return IGNORED;
        if (answerGreetings && GREETING.matcher(heard).matches()) return new Result(heard.trim(), false, false);
        Matcher m = CALL.matcher(heard);
        String text;
        if (m.matches()) {
            text = m.group(1).trim();
            if (text.isEmpty()) return new Result("", true, false);
        } else if (now < openUntil) {
            text = heard.trim();
        } else {
            return IGNORED;
        }
        if (STOP.matcher(text).matches()) return new Result("", false, true);
        return new Result(text, false, false);
    }
}
