package com.bwetek.kira;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class PolicyTest {
    @Test
    public void overnightQuietWindow() {
        int[] q = Policy.parseQuiet("22-7");
        assertArrayEquals(new int[] {22, 7}, q);
        for (int h : new int[] {22, 23, 0, 3, 6}) assertTrue("h=" + h, Policy.isQuiet(h, q));
        for (int h : new int[] {7, 12, 21}) assertFalse("h=" + h, Policy.isQuiet(h, q));
    }

    @Test
    public void sameDayWindowAndDisabled() {
        assertTrue(Policy.isQuiet(13, Policy.parseQuiet("12-14")));
        assertFalse(Policy.isQuiet(14, Policy.parseQuiet("12-14")));
        assertNull(Policy.parseQuiet("8-8"));
        assertNull(Policy.parseQuiet("n'importe quoi"));
        assertNull(Policy.parseQuiet(null));
        assertFalse(Policy.isQuiet(3, null));
    }

    @Test
    public void levelsDecideVoice() {
        assertTrue(Policy.shouldSpeak("urgent", 12, "22-7", true));
        assertTrue(Policy.shouldSpeak("useful", 12, "22-7", true));
        assertFalse(Policy.shouldSpeak("later", 12, "22-7", true));
        assertFalse(Policy.shouldSpeak("urgent", 23, "22-7", true));   // heures calmes : jamais de voix
        assertFalse(Policy.shouldSpeak("urgent", 12, "22-7", false));  // voix coupée par le propriétaire
    }

    @Test
    public void spokenTextIsBounded() {
        StringBuilder body = new StringBuilder();
        for (int i = 0; i < 1000; i++) body.append('x');
        String text = Policy.spokenText("Titre", body.toString());
        assertTrue(text.startsWith("Titre. "));
        assertEquals(Policy.MAX_SPOKEN_CHARS, text.length());
        assertEquals("Titre seul", Policy.spokenText("Titre seul", ""));
    }
}
