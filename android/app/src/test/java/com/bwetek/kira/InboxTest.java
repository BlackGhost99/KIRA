package com.bwetek.kira;

import static org.junit.Assert.assertEquals;

import org.json.JSONException;
import org.junit.Test;

import java.util.List;

public class InboxTest {
    @Test
    public void readsServerAnswer() throws JSONException {
        List<Inbox.Message> m = Inbox.parse("{\"messages\":[{\"id\":7,\"level\":\"urgent\",\"title\":\"Salut\",\"body\":\"corps\"}],\"paused\":false}");
        assertEquals(1, m.size());
        assertEquals(7, m.get(0).id);
        assertEquals("urgent", m.get(0).level);
        assertEquals("corps", m.get(0).body);
    }

    @Test
    public void ignoresBrokenItemsAndFixesUnknownLevel() throws JSONException {
        List<Inbox.Message> m = Inbox.parse("{\"messages\":[5,null,{\"title\":\"  \"},{\"id\":2,\"level\":\"bizarre\",\"title\":\"Ok\"}]}");
        assertEquals(1, m.size());
        assertEquals("useful", m.get(0).level);
        assertEquals("", m.get(0).body);
    }

    @Test
    public void emptyAnswerGivesNoMessage() throws JSONException {
        assertEquals(0, Inbox.parse("{}").size());
    }

    @Test
    public void normalizesServerAddress() {
        assertEquals("http://192.168.1.20:8765", Api.normalize(" 192.168.1.20:8765/ "));
        assertEquals("https://kira.exemple.org", Api.normalize("https://kira.exemple.org//"));
        assertEquals("", Api.normalize("   "));
    }
}
