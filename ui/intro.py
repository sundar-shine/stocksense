"""StockSense logo intro (pure CSS, plays once when the app opens). No JavaScript needed."""

_LETTERS = lambda w, d0: "".join(f'<i style="animation-delay:{d0 + i * 0.075:.3f}s">{c}</i>' for i, c in enumerate(w))
_BARS = "".join(
    f'<b style="--m:{m}px;animation-delay:{(i * 0.09) % 0.5:.2f}s"{" class=c" if i == 5 else ""}></b>'
    for i, m in enumerate([40, 62, 90, 124, 160, 200, 160, 124, 90, 62, 40])
)

INTRO_HTML = (
    "<style>"
    "#ssi{position:fixed;inset:0;z-index:2147483000;background:#fdfcf9;display:flex;align-items:center;justify-content:center;"
    "animation:ssout .7s ease 6.9s forwards}"
    "@keyframes ssout{to{opacity:0;visibility:hidden}}"
    "#ssi .eqg{position:absolute;display:flex;align-items:center;gap:12px;animation:ssg 3.4s ease forwards;opacity:0}"
    "@keyframes ssg{0%{opacity:0;transform:scaleX(.05) scaleY(.3)}10%{opacity:1;transform:scaleX(1) scaleY(1)}"
    "86%{opacity:1;transform:scale(1)}100%{opacity:0;transform:scaleX(.03) scaleY(.2)}}"
    "#ssi .eqg b{display:block;width:14px;height:22px;border-radius:9px;background:#6f63ff;animation:sseq .55s ease-in-out infinite alternate}"
    "#ssi .eqg b.c{width:20px;background:#1b2cff}"
    "@keyframes sseq{from{height:22px}to{height:var(--m)}}"
    "#ssi .lock{display:flex;align-items:center;gap:30px;opacity:0;animation:sspop .7s cubic-bezier(.2,1.4,.4,1) 3.5s forwards}"
    "@keyframes sspop{0%{opacity:0;transform:scale(0) rotate(-14deg)}100%{opacity:1;transform:none}}"
    "#ssi .lock svg{width:190px;height:190px;flex:none}"
    "#ssi .tx{max-width:0;overflow:hidden;animation:sstx .8s ease 4.5s forwards;white-space:nowrap}"
    "@keyframes sstx{to{max-width:460px}}"
    "#ssi .tx div{font:700 92px/92px Poppins,Inter,sans-serif;letter-spacing:-.02em;color:#141a45}"
    "#ssi .tx i{display:inline-block;font-style:normal;opacity:0;animation:ssl .5s ease forwards}"
    "@keyframes ssl{from{opacity:0;transform:translateX(-26px)}to{opacity:1;transform:none}}"
    "@media (max-width:760px){"
    "#ssi .eqg{gap:7px}#ssi .eqg b{width:10px}#ssi .eqg b.c{width:14px}"
    "#ssi .lock{flex-direction:column;gap:14px}#ssi .lock svg{width:130px;height:130px}"
    "#ssi .tx{animation-name:sstxm}@keyframes sstxm{to{max-width:320px}}"
    "#ssi .tx div{font-size:52px;line-height:54px;text-align:center}}"
    "</style>"
    '<div id="ssi"><div class="eqg">' + _BARS + "</div>"
    '<div class="lock"><svg viewBox="30 25 240 250"><defs>'
    '<linearGradient id="ssL" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#27dcff"/><stop offset="1" stop-color="#00c2a8"/></linearGradient>'
    '<linearGradient id="ssR" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4af2b6"/><stop offset="1" stop-color="#11c29b"/></linearGradient>'
    '<linearGradient id="ssT" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b8f9ff"/><stop offset="1" stop-color="#6ff0e2"/></linearGradient></defs>'
    '<g stroke="#1b2cff" stroke-width="9" stroke-linejoin="round"><polygon points="50,95 150,150 150,260 50,205" fill="url(#ssL)"/>'
    '<polygon points="150,150 250,95 250,205 150,260" fill="url(#ssR)"/><polygon points="150,40 250,95 150,150 50,95" fill="url(#ssT)"/></g>'
    '<g transform="matrix(1,0.55,0,1,50,95)" stroke="#10153a"><line x1="18" x2="18" y1="26" y2="84" stroke-width="7"/><line x1="34" x2="34" y1="26" y2="84" stroke-width="3"/>'
    '<line x1="46" x2="46" y1="26" y2="84" stroke-width="9"/><line x1="62" x2="62" y1="26" y2="84" stroke-width="3"/><line x1="74" x2="74" y1="26" y2="84" stroke-width="6"/>'
    '<line x1="86" x2="86" y1="26" y2="84" stroke-width="3"/></g>'
    '<g transform="matrix(1,-0.55,0,1,150,150)" fill="#10153a"><rect x="14" y="66" width="17" height="34" rx="3"/><rect x="40" y="42" width="17" height="58" rx="3"/><rect x="66" y="16" width="17" height="84" rx="3"/></g></svg>'
    '<div class="tx"><div>' + _LETTERS("STOCK", 4.7) + "</div><div>" + _LETTERS("SENSE", 5.1) + "</div></div></div></div>"
)
