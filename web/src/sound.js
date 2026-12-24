// Âm báo tạo bằng Web Audio nên không cần tệp âm thanh.
let context;

function tone(frequency, start, length, volume) {
  const oscillator = context.createOscillator();
  const gain = context.createGain();
  oscillator.frequency.value = frequency;
  gain.gain.setValueAtTime(volume, context.currentTime + start);
  gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + start + length);
  oscillator.connect(gain).connect(context.destination);
  oscillator.start(context.currentTime + start);
  oscillator.stop(context.currentTime + start + length);
}

export function play(name) {
  if (localStorage.getItem("xomchat.muted") === "1") return;
  context ??= new AudioContext();
  if (name === "buzz") {
    for (let i = 0; i < 4; i++) tone(170, i * 0.13, 0.11, 0.25);
  } else {
    tone(660, 0, 0.12, 0.08);
    tone(880, 0.09, 0.16, 0.08);
  }
}
