package com.bwetek.kira;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.List;

/** Appels vers le serveur de KIRA (sortants uniquement). Aucune bibliothèque externe. */
final class Api {
    static final String VERSION = "0.1.0";
    private static final int MAX_BYTES = 256 * 1024;

    /** Le serveur a refusé l'appareil (jeton révoqué ou code d'appairage invalide). */
    static final class Refused extends IOException {
        final int status;

        Refused(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    private Api() {}

    /** « 192.168.1.20:8765 » ou « http://… » -> adresse sans « / » final. */
    static String normalize(String server) {
        String s = server == null ? "" : server.trim();
        if (s.isEmpty()) return "";
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://" + s;
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        return s;
    }

    /** Appairage : renvoie le jeton de l'appareil. */
    static String pair(String server, String code, String deviceName) throws IOException, JSONException {
        JSONObject body = new JSONObject()
                .put("code", code.trim()).put("name", deviceName).put("platform", "android").put("version", VERSION);
        String answer = request("POST", normalize(server) + "/api/core/pair", null, body.toString());
        String token = new JSONObject(answer).optString("token", "");
        if (token.isEmpty()) throw new IOException("Réponse inattendue du serveur.");
        return token;
    }

    /** Une réponse de KIRA : {@code reply} et l'identifiant de la conversation (à renvoyer au tour suivant). */
    static final class Reply {
        final String text;
        final String conversationId;

        Reply(String text, String conversationId) {
            this.text = text;
            this.conversationId = conversationId;
        }
    }

    /** Parle à KIRA (même agent et même mémoire que sur le PC). Peut durer : lecture jusqu'à 3 minutes. */
    static Reply chat(String server, String token, String message, String conversationId) throws IOException, JSONException {
        JSONObject body = new JSONObject().put("message", message);
        if (conversationId != null && !conversationId.isEmpty()) body.put("conversation_id", conversationId);  // identifiant texte (hexadécimal), pas un nombre
        JSONObject answer = new JSONObject(request("POST", normalize(server) + "/api/device/chat", token, body.toString(), 180000));
        String text = answer.optString("reply", "");
        if (text.isEmpty()) throw new IOException("Réponse vide du serveur.");
        return new Reply(text, answer.has("conversation_id") && !answer.isNull("conversation_id") ? String.valueOf(answer.get("conversation_id")) : "");
    }

    static List<Inbox.Message> fetch(String server, String token) throws IOException, JSONException {
        return Inbox.parse(request("GET", normalize(server) + "/api/device/outbox", token, null));
    }

    private static String request(String method, String url, String token, String json) throws IOException {
        return request(method, url, token, json, 15000);
    }

    private static String request(String method, String url, String token, String json, int readTimeoutMs) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setRequestMethod(method);
            c.setConnectTimeout(8000);
            c.setReadTimeout(readTimeoutMs);
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("Accept", "application/json");
            if (token != null) c.setRequestProperty("Authorization", "Device " + token);
            if (json != null) {
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                try (OutputStream out = c.getOutputStream()) {
                    out.write(json.getBytes(StandardCharsets.UTF_8));
                }
            }
            int status = c.getResponseCode();
            String text = read(status >= 400 ? c.getErrorStream() : c.getInputStream());
            if (status == 401 || status == 403) throw new Refused(status, message(text, "Appareil refusé par le serveur."));
            if (status >= 400) throw new IOException(message(text, "Erreur " + status + " du serveur."));
            return text;
        } finally {
            c.disconnect();
        }
    }

    private static String message(String body, String fallback) {
        try {
            String error = new JSONObject(body).optString("error", "");
            return error.isEmpty() ? fallback : error;
        } catch (JSONException e) {
            return fallback;
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        try (InputStream input = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int n;
            while ((n = input.read(buffer)) > 0) {
                out.write(buffer, 0, n);
                if (out.size() > MAX_BYTES) throw new IOException("Réponse trop grande.");
            }
            return out.toString("UTF-8");
        }
    }
}
