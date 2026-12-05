"""Terjemahan statis untuk video slime_mix: subtitle YouTube (SRT) + judul/deskripsi per bahasa.

Kalimat narasi bersifat baku (templat), jadi terjemahannya deterministik: tanpa AI, tanpa kuota.
Nama warna diterjemahkan untuk bahasa Indonesia; bahasa lain memakai nama warna Inggris.
"""
ING = {
    "id": dict(red="merah", yellow="kuning", blue="biru", white="putih", black="hitam"),
    "es": dict(red="rojo", yellow="amarillo", blue="azul", white="blanco", black="negro"),
    "pt": dict(red="vermelho", yellow="amarelo", blue="azul", white="branco", black="preto"),
    "fr": dict(red="rouge", yellow="jaune", blue="bleu", white="blanc", black="noir"),
    "de": dict(red="Rot", yellow="Gelb", blue="Blau", white="Weiß", black="Schwarz"),
    "hi": dict(red="लाल", yellow="पीला", blue="नीला", white="सफेद", black="काला"),
    "ja": dict(red="赤", yellow="黄色", blue="青", white="白", black="黒"),
    "ko": dict(red="빨강", yellow="노랑", blue="파랑", white="흰색", black="검정"),
    "ar": dict(red="الأحمر", yellow="الأصفر", blue="الأزرق", white="الأبيض", black="الأسود"),
    "tr": dict(red="kırmızı", yellow="sarı", blue="mavi", white="beyaz", black="siyah"),
}

# leads: [pertama, berikutnya, lalu, terakhir]
T = {
    "id": dict(intro="Halo teman-teman! Ayo buat warna {color} bersama!", leads=["Pertama,", "Selanjutnya,", "Lalu,", "Dan terakhir,"],
               amount="{lead} {n}% {ing}!", mix="Sekarang lihat warnanya berputar jadi satu!", reveal="Ta-da! Ini warna {color}!",
               cta="Warna apa selanjutnya? Tulis di komentar, dan jangan lupa subscribe!",
               title="Cara Mencampur Cat Warna {color} 🎨 ({parts})",
               desc="Cara membuat warna {color}: warna apa saja yang menghasilkan {color}? Lihat penyihir slime kecil mencampurnya langkah demi langkah!\n\n🎨 CAMPURAN CAT (perkiraan)\n{recipe}\n\nKode hex: {hex}\n\nCoba sendiri dengan cat asli dan ceritakan hasilnya!\n👉 Warna apa yang harus kita campur berikutnya? Tulis di komentar.\n\nSubscribe untuk resep warna lainnya."),
    "es": dict(intro="¡Hola amigos! ¡Vamos a hacer {color} juntos!", leads=["Primero,", "Luego,", "Después,", "Y por último,"],
               amount="{lead} {n}% {ing}!", mix="¡Ahora mira cómo se mezclan los colores!", reveal="¡Tachán! ¡Es {color}!",
               cta="¿Qué color mezclamos ahora? ¡Escríbelo en los comentarios y suscríbete!",
               title="Cómo mezclar el color {color} 🎨 ({parts})",
               desc="Cómo hacer el color {color}: ¿qué colores forman {color}? ¡Mira al pequeño mago slime mezclarlo paso a paso!\n\n🎨 MEZCLA DE PINTURA (aproximada)\n{recipe}\n\nCódigo hex: {hex}\n\n¡Pruébalo con pintura de verdad y cuéntanos qué obtienes!\n👉 ¿Qué color mezclamos después? Escríbelo en los comentarios.\n\nSuscríbete para más recetas de colores."),
    "pt": dict(intro="Oi, amigos! Vamos fazer {color} juntos!", leads=["Primeiro,", "Depois,", "Em seguida,", "E por último,"],
               amount="{lead} {n}% {ing}!", mix="Agora veja as cores se misturando!", reveal="Tcharam! É {color}!",
               cta="Qual cor vamos misturar agora? Comente e se inscreva!",
               title="Como misturar a cor {color} 🎨 ({parts})",
               desc="Como fazer a cor {color}: quais cores formam {color}? Veja o pequeno mago slime misturando passo a passo!\n\n🎨 MISTURA DE TINTA (estimativa)\n{recipe}\n\nCódigo hex: {hex}\n\nTente com tinta de verdade e conte o que você obteve!\n👉 Qual cor vamos misturar a seguir? Comente abaixo.\n\nInscreva-se para mais receitas de cores."),
    "fr": dict(intro="Salut les amis ! Faisons du {color} ensemble !", leads=["D'abord,", "Ensuite,", "Puis,", "Et enfin,"],
               amount="{lead} {n}% de {ing} !", mix="Regardez les couleurs se mélanger !", reveal="Tada ! C'est du {color} !",
               cta="Quelle couleur mélange-t-on ensuite ? Dites-le en commentaire et abonnez-vous !",
               title="Comment faire la couleur {color} 🎨 ({parts})",
               desc="Comment faire la couleur {color} : quelles couleurs donnent {color} ? Regardez le petit magicien slime les mélanger étape par étape !\n\n🎨 MÉLANGE DE PEINTURE (estimation)\n{recipe}\n\nCode hex : {hex}\n\nEssayez avec de la vraie peinture !\n👉 Quelle couleur mélanger ensuite ? Dites-le en commentaire.\n\nAbonnez-vous pour d'autres recettes de couleurs."),
    "de": dict(intro="Hallo Freunde! Lasst uns {color} mischen!", leads=["Zuerst:", "Als Nächstes:", "Dann:", "Und zum Schluss:"],
               amount="{lead} {n}% {ing}!", mix="Seht zu, wie sich die Farben vermischen!", reveal="Tada! Das ist {color}!",
               cta="Welche Farbe mischen wir als Nächstes? Schreibt es in die Kommentare und abonniert!",
               title="So mischt man die Farbe {color} 🎨 ({parts})",
               desc="So entsteht die Farbe {color}: Welche Farben ergeben {color}? Seht dem kleinen Slime-Zauberer beim Mischen zu!\n\n🎨 FARBMISCHUNG (Schätzung)\n{recipe}\n\nHex-Code: {hex}\n\nProbiert es mit echter Farbe aus!\n👉 Welche Farbe mischen wir als Nächstes? Schreibt es in die Kommentare.\n\nAbonniert für mehr Farbrezepte."),
    "hi": dict(intro="नमस्ते दोस्तों! चलो साथ में {color} बनाते हैं!", leads=["सबसे पहले,", "फिर,", "उसके बाद,", "और आखिर में,"],
               amount="{lead} {n}% {ing}!", mix="अब देखो रंग कैसे घुल-मिल जाते हैं!", reveal="ता-दा! यह है {color}!",
               cta="अगला कौन सा रंग मिलाएँ? कमेंट में बताओ और सब्सक्राइब करो!",
               title="{color} रंग कैसे बनाएँ 🎨 ({parts})",
               desc="{color} रंग कैसे बनाएँ: कौन से रंग मिलकर {color} बनाते हैं? छोटे स्लाइम जादूगर को कदम-दर-कदम रंग मिलाते देखो!\n\n🎨 पेंट मिश्रण (अनुमानित)\n{recipe}\n\nहेक्स कोड: {hex}\n\nअसली पेंट से खुद आज़माओ!\n👉 अगला कौन सा रंग मिलाएँ? कमेंट में बताओ।\n\nऔर रंगों की रेसिपी के लिए सब्सक्राइब करो।"),
    "ja": dict(intro="みんな、こんにちは！いっしょに{color}をつくろう！", leads=["まず、", "つぎに、", "それから、", "さいごに、"],
               amount="{lead}{ing}を{n}%！", mix="色がまざっていくのを見てね！", reveal="じゃーん！{color}のできあがり！",
               cta="つぎはどの色をまぜる？コメントで教えてね。チャンネル登録もよろしく！",
               title="{color}の作り方 🎨 ({parts})",
               desc="{color}の作り方：どの色をまぜると{color}になる？ちいさなスライムの魔法使いが、ステップごとにまぜるよ！\n\n🎨 絵の具のまぜ方（目安）\n{recipe}\n\n16進コード：{hex}\n\n本物の絵の具でためしてみてね！\n👉 つぎはどの色をまぜる？コメントで教えてね。\n\nほかの色のレシピはチャンネル登録で。"),
    "ko": dict(intro="안녕 친구들! 같이 {color} 색을 만들어 보자!", leads=["먼저,", "다음으로,", "그다음,", "마지막으로,"],
               amount="{lead} {ing} {n}%!", mix="이제 색이 섞이는 걸 봐요!", reveal="짠! {color} 완성!",
               cta="다음엔 어떤 색을 섞을까요? 댓글로 알려주고 구독해 주세요!",
               title="{color} 색 만드는 법 🎨 ({parts})",
               desc="{color} 색 만드는 법: 어떤 색을 섞으면 {color}이 될까요? 작은 슬라임 마법사가 하나씩 섞어 줘요!\n\n🎨 물감 혼합 (대략)\n{recipe}\n\n헥스 코드: {hex}\n\n진짜 물감으로 직접 해 보세요!\n👉 다음엔 어떤 색을 섞을까요? 댓글로 알려 주세요.\n\n더 많은 색 레시피는 구독!"),
    "ar": dict(intro="أهلاً يا أصدقاء! هيا نصنع اللون {color} معاً!", leads=["أولاً،", "ثم،", "بعد ذلك،", "وأخيراً،"],
               amount="{lead} {n}% من {ing}!", mix="الآن شاهدوا الألوان تمتزج معاً!", reveal="تادا! إنه {color}!",
               cta="أي لون نمزج بعد ذلك؟ اكتبوا في التعليقات واشتركوا!",
               title="كيف تصنع اللون {color} 🎨 ({parts})",
               desc="كيف تصنع اللون {color}: ما الألوان التي تكوّن {color}؟ شاهد ساحر السلايم الصغير وهو يمزجها خطوة بخطوة!\n\n🎨 خلطة الألوان (تقريبية)\n{recipe}\n\nرمز hex: {hex}\n\nجرّبها بنفسك بألوان حقيقية!\n👉 أي لون نمزج بعد ذلك؟ اكتب في التعليقات.\n\nاشترك للمزيد من وصفات الألوان."),
    "tr": dict(intro="Merhaba arkadaşlar! Haydi birlikte {color} yapalım!", leads=["Önce,", "Sonra,", "Ardından,", "Son olarak,"],
               amount="{lead} %{n} {ing}!", mix="Şimdi renklerin karıştığını izleyin!", reveal="Tada! İşte {color}!",
               cta="Sırada hangi rengi karıştıralım? Yorumlara yazın ve abone olun!",
               title="{color} rengi nasıl yapılır 🎨 ({parts})",
               desc="{color} rengi nasıl yapılır: hangi renkler {color} yapar? Küçük slime büyücüsünün adım adım karıştırmasını izleyin!\n\n🎨 BOYA KARIŞIMI (tahmini)\n{recipe}\n\nHex kodu: {hex}\n\nGerçek boyayla kendiniz deneyin!\n👉 Sırada hangi rengi karıştıralım? Yorumlara yazın.\n\nDaha fazla renk tarifi için abone olun."),
}
SUPPORTED = ["en"] + list(T)

COLOR_ID = {
    "orange": "Oranye", "green": "Hijau", "purple": "Ungu", "pink": "Merah Muda", "brown": "Cokelat", "teal": "Hijau Tosca",
    "turquoise": "Pirus", "magenta": "Magenta", "lime": "Hijau Limau", "violet": "Ungu Violet", "peach": "Persik", "mint": "Hijau Mint",
    "lavender": "Lavender", "coral": "Koral", "olive": "Hijau Zaitun", "gold": "Emas", "maroon": "Merah Marun", "navy": "Biru Tua",
    "beige": "Krem", "cyan": "Sian", "banana": "Pisang", "lemon": "Lemon", "strawberry": "Stroberi", "cherry": "Ceri", "apple": "Apel",
    "grape": "Anggur", "blueberry": "Blueberry", "mango": "Mangga", "watermelon": "Semangka", "avocado": "Alpukat", "coffee": "Kopi",
    "bubblegum": "Permen Karet", "sunshine": "Cahaya Matahari", "sunset": "Senja", "rose": "Mawar", "ocean": "Samudra", "sky": "Langit",
    "grass": "Rumput", "sand": "Pasir", "rust": "Karat", "pumpkin": "Labu", "carrot": "Wortel", "tangerine": "Jeruk Mandarin",
    "honey": "Madu", "butter": "Mentega", "cream": "Krem", "caramel": "Karamel", "chocolate": "Cokelat", "cinnamon": "Kayu Manis",
    "pistachio": "Pistachio", "kiwi": "Kiwi", "melon": "Melon", "raspberry": "Raspberi", "plum": "Plum", "blackberry": "Blackberry",
    "cottoncandy": "Gula Kapas", "flamingo": "Flamingo", "seafoam": "Hijau Busa Laut", "jade": "Giok", "emerald": "Zamrud",
    "sapphire": "Safir", "ruby": "Rubi", "amber": "Ambar", "bronze": "Perunggu", "copper": "Tembaga", "charcoal": "Arang",
    "denim": "Denim", "midnight": "Tengah Malam", "ice": "Es", "lilac": "Lilac", "periwinkle": "Biru Periwinkle", "sage": "Hijau Sage",
    "forest": "Hijau Hutan", "ginger": "Jahe", "blush": "Merah Muda Blush",
}


def color_name(c: dict, lang: str) -> str:
    lab = c["label"]
    if lang == "id":
        return COLOR_ID.get(lab.lower().replace(" ", ""), lab)
    return lab


def cue_text(c: dict, cid: str, lang: str, en_text: str) -> str:
    """Teks satu kalimat narasi dalam bahasa lang (en = teks asli)."""
    if lang == "en" or lang not in T:
        return en_text
    t, keys, col = T[lang], list(c["paint_keys"]), color_name(c, lang)
    if cid == "intro":
        return t["intro"].format(color=col)
    if cid.startswith("ling:"):
        k = cid.split(":", 1)[1]
        i = keys.index(k)
        lead = t["leads"][3 if (i == len(keys) - 1 and len(keys) > 1) else min(i, 2)]
        return t["amount"].format(lead=lead, n=c["paint"][k], ing=ING[lang][k])
    if cid == "reveal":
        return t["reveal"].format(color=col)
    return t[cid]   # mix, cta


def _ts(x: float) -> str:
    ms = int(round(x * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(c: dict, cues: list, lang: str) -> str:
    """cues = [(id, mulai, selesai, teks_en)] -> isi berkas .srt."""
    out = []
    for n, (cid, st, en, text) in enumerate(cues, 1):
        out.append(f"{n}\n{_ts(st)} --> {_ts(en)}\n{cue_text(c, cid, lang, text)}\n")
    return "\n".join(out)


def localized(c: dict, lang: str):
    """(judul, deskripsi) dalam bahasa lang, atau None bila bahasa tidak didukung."""
    if lang not in T:
        return None
    t, col = T[lang], color_name(c, lang)
    ing = ING[lang]
    names = [ing[k] for k in c["paint_keys"] if c["paint"][k] > 0]
    recipe = ", ".join(f"{c['paint'][k]}% {ing[k]}" for k in c["paint_keys"] if c["paint"][k] > 0)
    title = t["title"].format(color=col, parts=" + ".join(names[:3]))[:90]
    desc = t["desc"].format(color=col, recipe=recipe, hex=c["hex"])
    return title, desc


# ---------------------------------------------------------------- video kompilasi (slime_compilation)
def srt_multi(items: list, lang: str) -> str:
    """items = [(komposisi, cues, offset_detik)] -> satu berkas .srt untuk seluruh video kompilasi."""
    out, n = [], 0
    for c, cues, off in items:
        for cid, st, en, text in cues:
            n += 1
            out.append(f"{n}\n{_ts(st + off)} --> {_ts(en + off)}\n{cue_text(c, cid, lang, text)}\n")
    return "\n".join(out)


COMP = {
    "id": dict(title="Cara Mencampur {n} Warna 🎨 {names} dan Lainnya | Penyihir Slime",
               head="Lihat penyihir slime kecil mencampur {n} warna, langkah demi langkah!", chap="BAB",
               tail="Coba sendiri dengan cat asli dan ceritakan hasilnya!\n👉 Warna apa yang harus kita campur berikutnya? Tulis di komentar.\n\nSubscribe untuk resep warna lainnya."),
    "es": dict(title="Cómo mezclar {n} colores 🎨 {names} y más | Mago Slime",
               head="¡Mira al pequeño mago slime mezclar {n} colores paso a paso!", chap="CAPÍTULOS",
               tail="¡Pruébalo con pintura de verdad y cuéntanos qué obtienes!\n👉 ¿Qué color mezclamos después? Escríbelo en los comentarios.\n\nSuscríbete para más recetas de colores."),
    "pt": dict(title="Como misturar {n} cores 🎨 {names} e mais | Mago Slime",
               head="Veja o pequeno mago slime misturando {n} cores passo a passo!", chap="CAPÍTULOS",
               tail="Tente com tinta de verdade e conte o que você obteve!\n👉 Qual cor vamos misturar a seguir? Comente abaixo.\n\nInscreva-se para mais receitas de cores."),
}


def localized_comp(comps: list, chapters: list, lang: str):
    """(judul, deskripsi) kompilasi dalam bahasa lang; chapters = [(detik_mulai, indeks_komposisi)]. None bila belum didukung."""
    if lang not in COMP:
        return None
    t = COMP[lang]
    names = ", ".join(color_name(c, lang) for c in comps[:3])
    def ts(x):
        x = int(x)
        return f"{x // 3600}:{x % 3600 // 60:02d}:{x % 60:02d}" if x >= 3600 else f"{x // 60}:{x % 60:02d}"
    lines = [f"{ts(st)} {color_name(comps[i], lang)}" for st, i in chapters]
    title = t["title"].format(n=len(comps), names=names)[:100]
    desc = t["head"].format(n=len(comps)) + f"\n\n{t['chap']}\n" + "\n".join(lines) + "\n\n" + t["tail"]
    return title, desc
