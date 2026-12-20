package com.bwetek.kira;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class WakeTest {
    @Test
    public void callWithQuestion() {
        Wake.Result r = Wake.interpret("Kira, quelle heure est-il ?", 1000, 0);
        assertTrue(r.accepted());
        assertEquals("quelle heure est-il ?", r.command);
    }

    @Test
    public void variantsAndPrefixes() {
        assertEquals("allume", Wake.interpret("hey Kiara allume", 0, 0).command);
        assertEquals("allume", Wake.interpret("Salut KYRA, allume", 0, 0).command);
    }

    @Test
    public void callAloneIsAGreeting() {
        Wake.Result r = Wake.interpret("Kira", 0, 0);
        assertTrue(r.greeting);
        assertFalse(r.accepted());
    }

    @Test
    public void otherSpeechIsIgnoredWhenClosed() {
        assertFalse(Wake.interpret("on mange à quelle heure ce soir", 5000, 0).accepted());
        assertFalse(Wake.interpret("kirakou est parti", 5000, 0).accepted());  // « kira » doit être un mot entier
        assertFalse(Wake.interpret("", 0, 0).accepted());
        assertFalse(Wake.interpret(null, 0, 0).accepted());
    }

    @Test
    public void followUpIsAcceptedInsideTheWindowOnly() {
        assertEquals("et demain ?", Wake.interpret("et demain ?", 10_000, 30_000).command);
        assertFalse(Wake.interpret("et demain ?", 31_000, 30_000).accepted());
    }

    @Test
    public void stopPhrases() {
        assertTrue(Wake.interpret("Kira stop", 0, 0).stop);
        assertTrue(Wake.interpret("tais-toi", 10, 100).stop);
        assertFalse(Wake.interpret("tais-toi", 200, 100).stop);  // fenêtre fermée : ignoré
        assertFalse(Wake.interpret("Kira, arrête de plaisanter et explique", 0, 0).stop);
    }

    @Test
    public void plainGreetingAnswersWhenEnabled() {
        assertEquals("Bonjour", Wake.interpret("Bonjour", 0, 0, true).command);
        assertEquals("salut tout le monde", Wake.interpret("salut tout le monde", 0, 0, true).command);
        assertFalse(Wake.interpret("Bonjour", 0, 0).accepted());          // réglage coupé : ignoré
        assertFalse(Wake.interpret("bonjour madame, je voudrais un café", 0, 0, true).accepted());  // une vraie phrase pour quelqu'un d'autre
    }
}
