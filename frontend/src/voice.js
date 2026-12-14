// Voice help for the page. It uses the speech features built into the browser.
// No API key and no server call are needed. Some browsers do not offer these features.

const VOICE_LANG = { en: "en-IN", kn: "kn-IN", hi: "hi-IN" };

export function speechSupported() {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

// True when this browser offers a voice for the language (for example Kannada).
// Many computers have English voices only, so the page warns the user.
export function hasVoice(lang) {
  if (!speechSupported()) return false;
  const code = (VOICE_LANG[lang] || "en-IN").toLowerCase();
  const base = code.slice(0, 2);
  const voices = window.speechSynthesis.getVoices() || [];
  return voices.some((v) => {
    const spoken = (v.lang || "").replace("_", "-").toLowerCase();
    return spoken === code || spoken.startsWith(base);
  });
}

export function recognitionSupported() {
  return typeof window !== "undefined" && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

// Read a text out loud. Returns false when the browser cannot speak.
export function speak(text, lang, onDone) {
  if (!speechSupported() || !text) return false;
  stopSpeaking();
  const utterance = new SpeechSynthesisUtterance(text);
  const code = VOICE_LANG[lang] || "en-IN";
  utterance.lang = code;
  utterance.rate = 0.95;
  const voices = window.speechSynthesis.getVoices() || [];
  const exact = voices.find((v) => v.lang && v.lang.replace("_", "-").toLowerCase() === code.toLowerCase());
  const loose = exact || voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(code.slice(0, 2)));
  if (loose) utterance.voice = loose;
  if (onDone) {
    utterance.onend = onDone;
    utterance.onerror = onDone;
  }
  window.speechSynthesis.speak(utterance);
  return true;
}

export function stopSpeaking() {
  if (speechSupported()) window.speechSynthesis.cancel();
}

// Start listening. Returns { stop } or null when the browser has no voice input.
export function listen(lang, handlers = {}) {
  const Ctor = typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.lang = VOICE_LANG[lang] || "en-IN";
  rec.interimResults = true;
  rec.continuous = false;
  rec.maxAlternatives = 1;

  let finalText = "";
  rec.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const result = event.results[i];
      if (result.isFinal) finalText += result[0].transcript;
      else interim += result[0].transcript;
    }
    handlers.onText?.(finalText || interim, Boolean(finalText));
  };
  rec.onerror = (event) => handlers.onError?.(event.error || "error");
  rec.onend = () => handlers.onEnd?.(finalText);

  try {
    rec.start();
  } catch {
    return null;
  }
  return {
    stop() {
      try {
        rec.stop();
      } catch {
        /* already stopped */
      }
    },
  };
}
