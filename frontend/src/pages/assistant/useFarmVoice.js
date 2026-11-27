import { useEffect, useRef, useState } from 'react';

export default function useFarmVoice(onTranscript) {
  const controller = useRef(null);
  const transcript = useRef(onTranscript);
  transcript.current = onTranscript;
  const [state, setState] = useState({});

  useEffect(() => {
    let mounted = true;
    controller.current = window.AgriVoice?.create({
      onTranscript: text => transcript.current(text),
      onChange: voice => { if (mounted) setState(voice); },
    });
    return () => {
      mounted = false;
      controller.current?.cancel();
      controller.current = null;
    };
  }, []);

  return {
    ...state,
    languages: window.AgriVoice?.languages || [],
    start: () => controller.current?.start(),
    install: () => controller.current?.install(),
    speak: text => controller.current?.speak(text),
    changeLanguage: value => controller.current?.changeLanguage(value),
    setOnline: value => controller.current?.setOnline(value),
  };
}
