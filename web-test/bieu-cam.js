"use strict";
/* Bộ biểu cảm của XómChat: tự vẽ bằng SVG theo tinh thần mặt cười đầu những năm 2000.
   Mỗi mục: gõ tắt -> [tên, hình]. Cử động tắt khi máy bật "giảm chuyển động". */
const EMO = (() => {
  const INK = "#4a2f00";
  const eye = (x, y = 9.5) => `<ellipse cx="${x}" cy="${y}" rx="1.3" ry="2" fill="${INK}"/>`;
  const eyes = eye(8.5) + eye(15.5);
  const line = (d, w = 1.5, color = INK) => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
  const shut = line("M6.500 10q2 1.600 4 0M13.500 10q2 1.600 4 0"); // mắt nhắm
  const glee = line("M6.500 10.500l2-2.500 2 2.500M13.500 10.500l2-2.500 2 2.500"); // mắt cười tít
  const smile = line("M7 14.300q5 4.700 10 0");
  const grin = `<path d="M6.300 13h11.400q-.7 6.600-5.700 6.600T6.300 13z" fill="#8c1c13" stroke="${INK}"/><path d="M7 13.500h10l-.5 1.700h-9z" fill="#fff"/><path d="M9 18.300q3-2 6 0-3 1.800-6 0z" fill="#ff7d7d"/>`;
  const heart = (x, y, s) => `<path transform="translate(${x} ${y}) scale(${s})" d="M0 3.500C-6-.5-3.500-4.500 0-1.800 3.500-4.500 6-.5 0 3.500z" fill="#e3202c" stroke="#8c0d16" stroke-width=".7"/>`;
  const hand = (x, y, r = 0) => `<g transform="translate(${x} ${y}) rotate(${r})"><path d="M-2.500 3V-1.500q0-1 .9-1t.9 1V-3.300q0-1 .9-1t.9 1v.9q.2-.9 1-.8t.8 1V.8Q2.900 3.800.2 3.800z" fill="#ffe28a" stroke="#a86f00" stroke-width=".9"/></g>`;
  const anim = (name, body, extra = "") => `<g class="${name}" ${extra}>${body}</g>`;
  const FACES = { y: ["#fff6b0", "#ffd42e", "#eda00a", "#a86f00"], r: ["#ffb39c", "#f0553a", "#c22a18", "#7d150a"], g: ["#e6f7a0", "#a5cf4a", "#6e9d1f", "#466b0c"] };
  const face = (parts, tone = "y") => { const [a, b, c, edge] = FACES[tone];
    return `<defs><radialGradient id="f" cx=".38" cy=".28" r=".8"><stop offset="0" stop-color="${a}"/><stop offset=".5" stop-color="${b}"/><stop offset="1" stop-color="${c}"/></radialGradient></defs><circle cx="12" cy="12" r="10.300" fill="url(#f)" stroke="${edge}"/>${parts}`; };
  const CSS = `g{transform-box:fill-box;transform-origin:center}
.nod{animation:nod .5s ease-in-out infinite alternate}@keyframes nod{to{transform:translateY(1.500px)}}
.roll{transform-box:view-box;animation:roll 1.600s ease-in-out infinite alternate}@keyframes roll{from{transform:rotate(-35deg)}to{transform:rotate(35deg)}}
.spin{animation:spin 1.500s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
.beat{animation:beat .6s ease-in-out infinite alternate}@keyframes beat{to{transform:scale(1.250)}}
.drop{animation:drop 1s linear infinite}@keyframes drop{from{transform:translateY(-1px)}to{transform:translateY(7px);opacity:0}}
.rise{animation:rise 1.600s ease-out infinite}@keyframes rise{from{transform:translateY(2px)}to{transform:translateY(-3px);opacity:.1}}
.wave{transform-origin:50% 100%;animation:wave .35s ease-in-out infinite alternate}@keyframes wave{from{transform:rotate(-18deg)}to{transform:rotate(18deg)}}
.clapL{animation:clap .28s ease-in-out infinite alternate}@keyframes clap{to{transform:translateX(1.800px)}}
.clapR{animation:clap2 .28s ease-in-out infinite alternate}@keyframes clap2{to{transform:translateX(-1.800px)}}
.wink{animation:show 1.800s steps(1) infinite}@keyframes show{0%,45%{opacity:0}46%,100%{opacity:1}}
.open{animation:hide 1.800s steps(1) infinite}@keyframes hide{0%,45%{opacity:1}46%,100%{opacity:0}}
.lick{transform-origin:50% 0;animation:lick .5s ease-in-out infinite alternate}@keyframes lick{to{transform:scaleY(.6)}}
.shiver{animation:shiver .12s linear infinite alternate}@keyframes shiver{from{transform:translateX(-.7px)}to{transform:translateX(.7px)}}
@media (prefers-reduced-motion:reduce){g{animation:none!important}.open{opacity:0}}`;
  const uri = (body) => "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><style>${CSS}</style>${body}</svg>`);
  const tear = `<path d="M0-2.500q2 2.700 0 4-2-1.300 0-4z" fill="#5db4f2" stroke="#2276b8" stroke-width=".5"/>`;
  const swirl = (x) => `<g transform="translate(${x} 9.500)">${anim("spin", `<circle r="3.200" fill="#fff" stroke="${INK}" stroke-width=".8"/>${line("M0 0q1.200-1 1.300.4T-.6 1.500-1.700-.8 1-2.100", .9)}`)}</g>`;
  const set = {
    ":)": ["cười", face(eyes + smile)],
    ":(": ["buồn", face(eyes + line("M7.300 17.300q4.700-4.300 9.400 0"))],
    ":D": ["cười to", face(eyes + grin)],
    ";)": ["nháy mắt", face(eye(8.5) + anim("open", eye(15.5)) + anim("wink", line("M13.300 10q2.200-1.800 4.400 0")) + smile)],
    ":P": ["lè lưỡi", face(eyes + anim("lick", '<path d="M10 15.500h5v2.700q0 2.500-2.500 2.500T10 18.200z" fill="#f2566a" stroke="#8c1c2c" stroke-width=".9"/>') + line("M7 14.500q5 2.400 10 0"))],
    ":x": ["yêu quá", face(anim("beat", heart(8, 9.3, .85)) + anim("beat", heart(16, 9.3, .85)) + smile)],
    ":))": ["cười lớn", anim("nod", face(glee + grin))],
    "=))": ["cười lăn", anim("roll", face(glee + grin + `<g transform="translate(5 12.500)">${tear}</g>`))],
    ":((": ["khóc oà", face(shut + `<path d="M8.500 18.500q0-4 3.500-4t3.500 4q-3.500-1.500-7 0z" fill="#8c1c13" stroke="${INK}"/><g transform="translate(6.500 13.500)">${anim("drop", tear)}</g><g transform="translate(17.500 13.500)">${anim("drop", tear, 'style="animation-delay:-.5s"')}</g>`)],
    ":-*": ["hôn", face(eye(7.5) + line("M12 10q2-1.600 4 0") + '<path d="M9.500 14.500q2.500-1.200 2.700.5 1.900.4 0 1.600.3 2-2.700.9 1.800-1.400 0-3z" fill="#e3202c" stroke="#8c0d16" stroke-width=".7"/>' + anim("rise", heart(18.5, 11, .8)))],
    ":-O": ["ngạc nhiên", face(line("M6.800 6q1.700-1.200 3.200-.3M14 5.700q1.500-.9 3.200.3", 1.1) + eyes + `<ellipse cx="12" cy="16.500" rx="2.300" ry="3" fill="#8c1c13" stroke="${INK}"/>`)],
    "B-)": ["ngầu", face('<path d="M3 7.500h18v1.200l-1.300.5q-.3 4.300-3.700 4.300-3 0-3.400-3.600h-1.200Q11 13.500 8 13.500q-3.400 0-3.700-4.300L3 8.700z" fill="#1b1b22"/><path d="M6.300 9l2 0-1.500 2.500M15 9l2 0-1.500 2.500" fill="none" stroke="#7d8fb5" stroke-width=".9"/>' + line("M8 16.500q4.500 2.500 8-.8"))],
    "x(": ["giận", anim("shiver", face(line("M5.800 6.500l4.500 2.300M18.200 6.500l-4.500 2.300", 1.7) + eye(8.7, 10.7) + eye(15.3, 10.7) + line("M7.800 17.300q4.200-3 8.400 0"), "r"))],
    ":-s": ["lo lắng", face(line("M6 7.300l3.500-1.600M18 7.300l-3.500-1.600", 1.1) + eyes + line("M6.500 16q1.500-2.200 2.900 0t2.800 0 2.700 0 2.600-.4"))],
    ":-?": ["suy nghĩ", face(line("M6.500 6.800h3.700M13.800 5.300q2-1 3.700.3", 1.1) + `<ellipse cx="9.200" cy="9.300" rx="1.200" ry="1.700" fill="${INK}"/><ellipse cx="16.200" cy="9" rx="1.200" ry="1.700" fill="${INK}"/>` + line("M10.500 15.300l5-.9")) + hand(8.3, 19.3, 25)],
    "=D>": ["vỗ tay", face(glee + line("M8 13.500q4 3.400 8 0")) + anim("clapL", hand(8.7, 19, 22)) + anim("clapR", hand(15.3, 19, -22))],
    "I-)": ["buồn ngủ", face(shut + `<ellipse cx="12" cy="16" rx="1.700" ry="1.400" fill="#8c1c13" stroke="${INK}" stroke-width=".8"/>`) + anim("rise", line("M17.500 2.500h4l-4 4.500h4", 1.6, "#2b4fa8"))],
    ":-&": ["muốn ói", anim("nod", face(line("M6.300 9.300l3.500 1M17.700 9.300l-3.500 1") + line("M6.800 16.300q1.300-1.700 2.600 0t2.600 0 2.600 0 2.600 0"), "g"))],
    "@-)": ["chóng mặt", face(swirl(7.8) + swirl(16.2) + line("M8 17.300q2-1.700 4 0t4-.3"))],
    "^:)^": ["bái phục", anim("nod", face(shut + smile) + hand(3.8, 16, -12) + hand(20.2, 16, 12))],
    ":-h": ["vẫy chào", face(eyes + smile) + anim("wave", hand(20, 14.500, 10))],
    "<3": ["trái tim", anim("beat", heart(12, 12.5, 2.3))],
    "@};-": ["hoa hồng", line("M12 11.500q1.500 5-.5 11", 1.7, "#2f7d1c") + '<path d="M12.500 17.500q4-3.800 6-1.500-1.700 3-6 1.500zM12 20q-4-3-5.700-.8 1.900 2.600 5.700.8z" fill="#4caa2f" stroke="#256b14" stroke-width=".7"/><path d="M6.800 5.500q2 .3 2.700-2Q12 .3 14.500 3.500q.7 2.300 2.700 2 .5 7.300-5.200 7.300T6.800 5.500z" fill="#e3202c" stroke="#8c0d16"/>' + line("M9.500 4.300q2.500 3.700 5 0M8.300 7.800q3.700 3.400 7.400 0", .9, "#8c0d16")],
    ":-q": ["chê", face(line("M6.300 7.500h4M13.700 7.500h4", 1.1) + eyes + line("M8 17q3.500-2.500 7 0")) + '<path d="M16 13h5.500v4H19l-.2 4q-1.900.3-1.900-1.700V17H16z" fill="#ffe28a" stroke="#a86f00"/>'],
  };
  return new Map(Object.entries(set).map(([code, [name, body]]) => [code, { name, src: uri(body) }]));
})();
