(() => {
  const languages = [['en-US', 'English (US)'], ['en-IN', 'English (India)'], ['kn-IN', 'Kannada'], ['hi-IN', 'Hindi']];

  function create({ onTranscript, onChange }) {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const synthesis = window.speechSynthesis;
    let state = {
      supported: Boolean(Recognition), canSpeak: Boolean(synthesis && window.SpeechSynthesisUtterance),
      language: languages[0][0], online: false, listening: false, checking: false, installable: false, notice: '',
    };
    let microphone;
    let utterance;
    let generation = 0;

    function update(patch) {
      state = { ...state, ...patch };
      onChange(state);
    }

    function stopSpeaking() {
      if (!utterance) return;
      utterance.onend = utterance.onerror = null;
      utterance = null;
      synthesis.cancel();
    }

    async function start() {
      if (state.listening) {
        microphone?.stop();
        return;
      }
      if (!Recognition || state.checking) return;
      const task = ++generation;
      const { language, online } = state;
      update({ checking: true, notice: '' });
      try {
        const recognition = new Recognition();
        recognition.lang = language;
        recognition.interimResults = false;
        const localCapable = 'processLocally' in recognition && typeof Recognition.available === 'function';
        const availability = localCapable
          ? await Recognition.available({ langs: [language], processLocally: true }).catch(() => 'unavailable')
          : 'unavailable';
        if (task !== generation) return;
        const installedLocally = availability === 'available';
        const installable = ['downloadable', 'downloading'].includes(availability) && typeof Recognition.install === 'function';
        update({ installable });
        if (!installedLocally && !online) {
          update({ notice: installable
            ? 'Install the speech language to dictate on this device.'
            : 'On-device speech is unavailable for this language. You can type or allow browser speech.' });
          return;
        }
        if (localCapable) recognition.processLocally = installedLocally;
        recognition.onresult = event => {
          if (task !== generation) return;
          const transcript = event.results[event.resultIndex || 0]?.[0]?.transcript;
          if (transcript) onTranscript(transcript);
        };
        recognition.onend = () => {
          if (task !== generation) return;
          microphone = null;
          update({ listening: false });
        };
        recognition.onerror = event => {
          if (task !== generation || event.error === 'aborted') return;
          update({ notice: event.error === 'no-speech' ? 'No speech detected. Select Dictate to try again.'
            : 'Microphone recognition failed. Check browser permissions or type your request.' });
        };
        stopSpeaking();
        microphone = recognition;
        recognition.start();
        update({ listening: true });
      } catch {
        if (task !== generation) return;
        microphone = null;
        update({ listening: false, notice: 'Could not start the microphone. Check browser permissions.' });
      } finally {
        if (task === generation) update({ checking: false });
      }
    }

    async function install() {
      if (!state.installable || state.checking || state.listening) return;
      const task = ++generation;
      update({ checking: true, notice: '' });
      let installed = false;
      try {
        installed = await Recognition.install({ langs: [state.language], processLocally: true });
      } catch {
        // A browser may deny or cancel the language-pack download.
      } finally {
        if (task === generation) update({ checking: false, installable: !installed, notice: installed
          ? 'Speech language installed. Select Dictate to start.' : 'The speech language could not be installed.' });
      }
    }

    function speak(text) {
      if (!state.canSpeak || state.listening || state.checking) return;
      const language = state.language.toLowerCase();
      const localVoices = synthesis.getVoices().filter(voice => voice.localService);
      const voice = localVoices.find(item => item.lang.toLowerCase() === language)
        || localVoices.find(item => item.lang.toLowerCase().split('-')[0] === language.split('-')[0]);
      if (!voice) {
        update({ notice: 'There is no installed read-aloud voice for this language.' });
        return;
      }
      stopSpeaking();
      const speech = new window.SpeechSynthesisUtterance(text);
      speech.lang = state.language;
      speech.voice = voice;
      speech.onend = speech.onerror = () => { if (utterance === speech) utterance = null; };
      utterance = speech;
      update({ notice: '' });
      synthesis.speak(speech);
    }

    function cancel() {
      generation += 1;
      if (microphone) {
        microphone.onend = microphone.onerror = microphone.onresult = null;
        microphone.abort();
        microphone = null;
      }
      stopSpeaking();
      update({ listening: false, checking: false, notice: '' });
    }

    onChange(state);
    return {
      start, install, speak, cancel,
      changeLanguage: value => update({ language: value, installable: false, notice: '' }),
      setOnline: online => update({ online }),
    };
  }

  window.AgriVoice = { create, languages };
})();
