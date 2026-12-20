package com.bwetek.kira;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class SpeechTextTest {
    @Test
    public void stripsMarkdownLinksAndUrls() {
        assertEquals("Titre Voici un lien et du gras.",
                SpeechText.clean("# Titre\nVoici [un lien](https://x.org) et **du gras**. https://autre.org"));
    }

    @Test
    public void codeAndTablesAreNotReadAloud() {
        String s = SpeechText.clean("Voilà :\n```python\nprint(1)\n```\n| a | b |\n|---|---|\n| 1 | 2 |\nFini.");
        assertFalse(s.contains("print"));
        assertFalse(s.contains("|"));
        assertTrue(s.endsWith("Le code est écrit à l'écran."));
    }

    @Test
    public void longTextIsCutAtASentence() {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < 80; i++) b.append("Ceci est une phrase numéro ").append(i).append(". ");
        String s = SpeechText.clean(b.toString());
        assertTrue(s.length() < SpeechText.MAX_CHARS + 60);
        assertTrue(s.contains("La suite est écrite à l'écran."));
    }

    @Test
    public void nullAndEmptyAreSafe() {
        assertEquals("", SpeechText.clean(null));
        assertEquals("", SpeechText.clean("   "));
    }
}
