package com.bwetek.kira;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** Message de la boîte d'envoi de KIRA et lecture de la réponse du serveur. */
final class Inbox {
    static final class Message {
        final long id;
        final String level;
        final String title;
        final String body;

        Message(long id, String level, String title, String body) {
            this.id = id;
            this.level = level;
            this.title = title;
            this.body = body;
        }
    }

    private Inbox() {}

    /** Lit {"messages":[{id, level, title, body}], ...}. Un élément illisible est ignoré, jamais fatal. */
    static List<Message> parse(String json) throws JSONException {
        List<Message> out = new ArrayList<>();
        JSONArray items = new JSONObject(json).optJSONArray("messages");
        if (items == null) return out;
        for (int i = 0; i < items.length(); i++) {
            JSONObject o = items.optJSONObject(i);
            if (o == null) continue;
            String title = o.optString("title", "").trim();
            if (title.isEmpty()) continue;
            String level = o.optString("level", "useful");
            if (!level.equals("urgent") && !level.equals("useful") && !level.equals("later")) level = "useful";
            out.add(new Message(o.optLong("id", i), level, title, o.optString("body", "")));
        }
        return out;
    }
}
