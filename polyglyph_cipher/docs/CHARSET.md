# Polyglyph 使用文字一覧と変換規則

> このファイルは `python tools/gen_charset_doc.py` で `polyglyph/charset.py` から自動生成されます。手で編集しないでください。

## 1. 概要

- 使用文字数: **394 字**（7文字体系）
- すべて Unicode 基本多言語面（BMP）の単一符号点。サロゲートペア・結合文字・異体字セレクタ・制御文字・書式文字を含まない
- すべて **NFC / NFD / NFKC / NFKD の4形式で不変**（テスト `test_every_char_is_normalization_stable` で機械検証）
- iOS / Android の標準キーボード（英字・日本語・ロシア語）で入力可能。専用フォント・専用入力アプリ不要
- 暗号文の先頭は固定文字列 `PG1:`（区切りの `:` は使用文字に含まれない）

| 体系 | 識別子 | 文字数（基数） | 1文字あたりの情報量 |
|---|---|---|---|
| キリル文字 | `cyr` | 16 | 4.00 ビット |
| ラテン文字 | `lat` | 48 | 5.58 ビット |
| ひらがな | `hira` | 44 | 5.46 ビット |
| 漢字 | `kanji` | 231 | 7.85 ビット |
| カタカナ | `kata` | 35 | 5.13 ビット |
| 数字 | `digit` | 8 | 3.00 ビット |
| 記号 | `sym` | 12 | 3.58 ビット |

体系を均等確率で選ぶため、平均 4.94 ビット/文字（約 1.62 文字/バイト）。

## 2. 文字一覧（正準順）

### キリル文字（16字）

```
БГДЖИЛПФЦЧШЩЫЭЮЯ
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | Б | U+0411 | CYRILLIC CAPITAL LETTER BE |
| 1 | Г | U+0413 | CYRILLIC CAPITAL LETTER GHE |
| 2 | Д | U+0414 | CYRILLIC CAPITAL LETTER DE |
| 3 | Ж | U+0416 | CYRILLIC CAPITAL LETTER ZHE |
| 4 | И | U+0418 | CYRILLIC CAPITAL LETTER I |
| 5 | Л | U+041B | CYRILLIC CAPITAL LETTER EL |
| 6 | П | U+041F | CYRILLIC CAPITAL LETTER PE |
| 7 | Ф | U+0424 | CYRILLIC CAPITAL LETTER EF |
| 8 | Ц | U+0426 | CYRILLIC CAPITAL LETTER TSE |
| 9 | Ч | U+0427 | CYRILLIC CAPITAL LETTER CHE |
| 10 | Ш | U+0428 | CYRILLIC CAPITAL LETTER SHA |
| 11 | Щ | U+0429 | CYRILLIC CAPITAL LETTER SHCHA |
| 12 | Ы | U+042B | CYRILLIC CAPITAL LETTER YERU |
| 13 | Э | U+042D | CYRILLIC CAPITAL LETTER E |
| 14 | Ю | U+042E | CYRILLIC CAPITAL LETTER YU |
| 15 | Я | U+042F | CYRILLIC CAPITAL LETTER YA |

### ラテン文字（48字）

```
ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | A | U+0041 | LATIN CAPITAL LETTER A |
| 1 | B | U+0042 | LATIN CAPITAL LETTER B |
| 2 | C | U+0043 | LATIN CAPITAL LETTER C |
| 3 | D | U+0044 | LATIN CAPITAL LETTER D |
| 4 | E | U+0045 | LATIN CAPITAL LETTER E |
| 5 | F | U+0046 | LATIN CAPITAL LETTER F |
| 6 | G | U+0047 | LATIN CAPITAL LETTER G |
| 7 | H | U+0048 | LATIN CAPITAL LETTER H |
| 8 | J | U+004A | LATIN CAPITAL LETTER J |
| 9 | K | U+004B | LATIN CAPITAL LETTER K |
| 10 | L | U+004C | LATIN CAPITAL LETTER L |
| 11 | M | U+004D | LATIN CAPITAL LETTER M |
| 12 | N | U+004E | LATIN CAPITAL LETTER N |
| 13 | P | U+0050 | LATIN CAPITAL LETTER P |
| 14 | Q | U+0051 | LATIN CAPITAL LETTER Q |
| 15 | R | U+0052 | LATIN CAPITAL LETTER R |
| 16 | S | U+0053 | LATIN CAPITAL LETTER S |
| 17 | T | U+0054 | LATIN CAPITAL LETTER T |
| 18 | U | U+0055 | LATIN CAPITAL LETTER U |
| 19 | V | U+0056 | LATIN CAPITAL LETTER V |
| 20 | W | U+0057 | LATIN CAPITAL LETTER W |
| 21 | X | U+0058 | LATIN CAPITAL LETTER X |
| 22 | Y | U+0059 | LATIN CAPITAL LETTER Y |
| 23 | Z | U+005A | LATIN CAPITAL LETTER Z |
| 24 | a | U+0061 | LATIN SMALL LETTER A |
| 25 | b | U+0062 | LATIN SMALL LETTER B |
| 26 | c | U+0063 | LATIN SMALL LETTER C |
| 27 | d | U+0064 | LATIN SMALL LETTER D |
| 28 | e | U+0065 | LATIN SMALL LETTER E |
| 29 | f | U+0066 | LATIN SMALL LETTER F |
| 30 | g | U+0067 | LATIN SMALL LETTER G |
| 31 | h | U+0068 | LATIN SMALL LETTER H |
| 32 | i | U+0069 | LATIN SMALL LETTER I |
| 33 | j | U+006A | LATIN SMALL LETTER J |
| 34 | k | U+006B | LATIN SMALL LETTER K |
| 35 | m | U+006D | LATIN SMALL LETTER M |
| 36 | n | U+006E | LATIN SMALL LETTER N |
| 37 | p | U+0070 | LATIN SMALL LETTER P |
| 38 | q | U+0071 | LATIN SMALL LETTER Q |
| 39 | r | U+0072 | LATIN SMALL LETTER R |
| 40 | s | U+0073 | LATIN SMALL LETTER S |
| 41 | t | U+0074 | LATIN SMALL LETTER T |
| 42 | u | U+0075 | LATIN SMALL LETTER U |
| 43 | v | U+0076 | LATIN SMALL LETTER V |
| 44 | w | U+0077 | LATIN SMALL LETTER W |
| 45 | x | U+0078 | LATIN SMALL LETTER X |
| 46 | y | U+0079 | LATIN SMALL LETTER Y |
| 47 | z | U+007A | LATIN SMALL LETTER Z |

### ひらがな（44字）

```
あいうえおかきくけこさしすせそたちつてとなにぬねのはひふほまみむめもやゆよらるれろわをん
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | あ | U+3042 | HIRAGANA LETTER A |
| 1 | い | U+3044 | HIRAGANA LETTER I |
| 2 | う | U+3046 | HIRAGANA LETTER U |
| 3 | え | U+3048 | HIRAGANA LETTER E |
| 4 | お | U+304A | HIRAGANA LETTER O |
| 5 | か | U+304B | HIRAGANA LETTER KA |
| 6 | き | U+304D | HIRAGANA LETTER KI |
| 7 | く | U+304F | HIRAGANA LETTER KU |
| 8 | け | U+3051 | HIRAGANA LETTER KE |
| 9 | こ | U+3053 | HIRAGANA LETTER KO |
| 10 | さ | U+3055 | HIRAGANA LETTER SA |
| 11 | し | U+3057 | HIRAGANA LETTER SI |
| 12 | す | U+3059 | HIRAGANA LETTER SU |
| 13 | せ | U+305B | HIRAGANA LETTER SE |
| 14 | そ | U+305D | HIRAGANA LETTER SO |
| 15 | た | U+305F | HIRAGANA LETTER TA |
| 16 | ち | U+3061 | HIRAGANA LETTER TI |
| 17 | つ | U+3064 | HIRAGANA LETTER TU |
| 18 | て | U+3066 | HIRAGANA LETTER TE |
| 19 | と | U+3068 | HIRAGANA LETTER TO |
| 20 | な | U+306A | HIRAGANA LETTER NA |
| 21 | に | U+306B | HIRAGANA LETTER NI |
| 22 | ぬ | U+306C | HIRAGANA LETTER NU |
| 23 | ね | U+306D | HIRAGANA LETTER NE |
| 24 | の | U+306E | HIRAGANA LETTER NO |
| 25 | は | U+306F | HIRAGANA LETTER HA |
| 26 | ひ | U+3072 | HIRAGANA LETTER HI |
| 27 | ふ | U+3075 | HIRAGANA LETTER HU |
| 28 | ほ | U+307B | HIRAGANA LETTER HO |
| 29 | ま | U+307E | HIRAGANA LETTER MA |
| 30 | み | U+307F | HIRAGANA LETTER MI |
| 31 | む | U+3080 | HIRAGANA LETTER MU |
| 32 | め | U+3081 | HIRAGANA LETTER ME |
| 33 | も | U+3082 | HIRAGANA LETTER MO |
| 34 | や | U+3084 | HIRAGANA LETTER YA |
| 35 | ゆ | U+3086 | HIRAGANA LETTER YU |
| 36 | よ | U+3088 | HIRAGANA LETTER YO |
| 37 | ら | U+3089 | HIRAGANA LETTER RA |
| 38 | る | U+308B | HIRAGANA LETTER RU |
| 39 | れ | U+308C | HIRAGANA LETTER RE |
| 40 | ろ | U+308D | HIRAGANA LETTER RO |
| 41 | わ | U+308F | HIRAGANA LETTER WA |
| 42 | を | U+3092 | HIRAGANA LETTER WO |
| 43 | ん | U+3093 | HIRAGANA LETTER N |

### 漢字（231字）

```
右雨円王音下火花貝学気九休金空月犬見五口校左三山子四糸字耳七車手出女小上森人水正生青夕石赤川先早草足村大男竹中虫町天田土二日年白八百文木本名目立力林六引羽雲園遠何科夏家歌画回会海絵外角楽活間丸岩顔汽記帰弓牛魚京強教近兄形計元言原戸古後語工公広交光考行高黄合谷国黒今才細作算止市矢姉思紙寺自時室社弱首秋週春書少場色食心新親図数西声星晴切雪船線前組走多体台地池知茶昼長鳥朝直通弟店点電冬当東答頭同道読内南肉馬売買麦半番父風分聞米歩母方北毎妹明鳴毛門夜野友用曜来里理話
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | 右 | U+53F3 | CJK UNIFIED IDEOGRAPH-53F3 |
| 1 | 雨 | U+96E8 | CJK UNIFIED IDEOGRAPH-96E8 |
| 2 | 円 | U+5186 | CJK UNIFIED IDEOGRAPH-5186 |
| 3 | 王 | U+738B | CJK UNIFIED IDEOGRAPH-738B |
| 4 | 音 | U+97F3 | CJK UNIFIED IDEOGRAPH-97F3 |
| 5 | 下 | U+4E0B | CJK UNIFIED IDEOGRAPH-4E0B |
| 6 | 火 | U+706B | CJK UNIFIED IDEOGRAPH-706B |
| 7 | 花 | U+82B1 | CJK UNIFIED IDEOGRAPH-82B1 |
| 8 | 貝 | U+8C9D | CJK UNIFIED IDEOGRAPH-8C9D |
| 9 | 学 | U+5B66 | CJK UNIFIED IDEOGRAPH-5B66 |
| 10 | 気 | U+6C17 | CJK UNIFIED IDEOGRAPH-6C17 |
| 11 | 九 | U+4E5D | CJK UNIFIED IDEOGRAPH-4E5D |
| 12 | 休 | U+4F11 | CJK UNIFIED IDEOGRAPH-4F11 |
| 13 | 金 | U+91D1 | CJK UNIFIED IDEOGRAPH-91D1 |
| 14 | 空 | U+7A7A | CJK UNIFIED IDEOGRAPH-7A7A |
| 15 | 月 | U+6708 | CJK UNIFIED IDEOGRAPH-6708 |
| 16 | 犬 | U+72AC | CJK UNIFIED IDEOGRAPH-72AC |
| 17 | 見 | U+898B | CJK UNIFIED IDEOGRAPH-898B |
| 18 | 五 | U+4E94 | CJK UNIFIED IDEOGRAPH-4E94 |
| 19 | 口 | U+53E3 | CJK UNIFIED IDEOGRAPH-53E3 |
| 20 | 校 | U+6821 | CJK UNIFIED IDEOGRAPH-6821 |
| 21 | 左 | U+5DE6 | CJK UNIFIED IDEOGRAPH-5DE6 |
| 22 | 三 | U+4E09 | CJK UNIFIED IDEOGRAPH-4E09 |
| 23 | 山 | U+5C71 | CJK UNIFIED IDEOGRAPH-5C71 |
| 24 | 子 | U+5B50 | CJK UNIFIED IDEOGRAPH-5B50 |
| 25 | 四 | U+56DB | CJK UNIFIED IDEOGRAPH-56DB |
| 26 | 糸 | U+7CF8 | CJK UNIFIED IDEOGRAPH-7CF8 |
| 27 | 字 | U+5B57 | CJK UNIFIED IDEOGRAPH-5B57 |
| 28 | 耳 | U+8033 | CJK UNIFIED IDEOGRAPH-8033 |
| 29 | 七 | U+4E03 | CJK UNIFIED IDEOGRAPH-4E03 |
| 30 | 車 | U+8ECA | CJK UNIFIED IDEOGRAPH-8ECA |
| 31 | 手 | U+624B | CJK UNIFIED IDEOGRAPH-624B |
| 32 | 出 | U+51FA | CJK UNIFIED IDEOGRAPH-51FA |
| 33 | 女 | U+5973 | CJK UNIFIED IDEOGRAPH-5973 |
| 34 | 小 | U+5C0F | CJK UNIFIED IDEOGRAPH-5C0F |
| 35 | 上 | U+4E0A | CJK UNIFIED IDEOGRAPH-4E0A |
| 36 | 森 | U+68EE | CJK UNIFIED IDEOGRAPH-68EE |
| 37 | 人 | U+4EBA | CJK UNIFIED IDEOGRAPH-4EBA |
| 38 | 水 | U+6C34 | CJK UNIFIED IDEOGRAPH-6C34 |
| 39 | 正 | U+6B63 | CJK UNIFIED IDEOGRAPH-6B63 |
| 40 | 生 | U+751F | CJK UNIFIED IDEOGRAPH-751F |
| 41 | 青 | U+9752 | CJK UNIFIED IDEOGRAPH-9752 |
| 42 | 夕 | U+5915 | CJK UNIFIED IDEOGRAPH-5915 |
| 43 | 石 | U+77F3 | CJK UNIFIED IDEOGRAPH-77F3 |
| 44 | 赤 | U+8D64 | CJK UNIFIED IDEOGRAPH-8D64 |
| 45 | 川 | U+5DDD | CJK UNIFIED IDEOGRAPH-5DDD |
| 46 | 先 | U+5148 | CJK UNIFIED IDEOGRAPH-5148 |
| 47 | 早 | U+65E9 | CJK UNIFIED IDEOGRAPH-65E9 |
| 48 | 草 | U+8349 | CJK UNIFIED IDEOGRAPH-8349 |
| 49 | 足 | U+8DB3 | CJK UNIFIED IDEOGRAPH-8DB3 |
| 50 | 村 | U+6751 | CJK UNIFIED IDEOGRAPH-6751 |
| 51 | 大 | U+5927 | CJK UNIFIED IDEOGRAPH-5927 |
| 52 | 男 | U+7537 | CJK UNIFIED IDEOGRAPH-7537 |
| 53 | 竹 | U+7AF9 | CJK UNIFIED IDEOGRAPH-7AF9 |
| 54 | 中 | U+4E2D | CJK UNIFIED IDEOGRAPH-4E2D |
| 55 | 虫 | U+866B | CJK UNIFIED IDEOGRAPH-866B |
| 56 | 町 | U+753A | CJK UNIFIED IDEOGRAPH-753A |
| 57 | 天 | U+5929 | CJK UNIFIED IDEOGRAPH-5929 |
| 58 | 田 | U+7530 | CJK UNIFIED IDEOGRAPH-7530 |
| 59 | 土 | U+571F | CJK UNIFIED IDEOGRAPH-571F |
| 60 | 二 | U+4E8C | CJK UNIFIED IDEOGRAPH-4E8C |
| 61 | 日 | U+65E5 | CJK UNIFIED IDEOGRAPH-65E5 |
| 62 | 年 | U+5E74 | CJK UNIFIED IDEOGRAPH-5E74 |
| 63 | 白 | U+767D | CJK UNIFIED IDEOGRAPH-767D |
| 64 | 八 | U+516B | CJK UNIFIED IDEOGRAPH-516B |
| 65 | 百 | U+767E | CJK UNIFIED IDEOGRAPH-767E |
| 66 | 文 | U+6587 | CJK UNIFIED IDEOGRAPH-6587 |
| 67 | 木 | U+6728 | CJK UNIFIED IDEOGRAPH-6728 |
| 68 | 本 | U+672C | CJK UNIFIED IDEOGRAPH-672C |
| 69 | 名 | U+540D | CJK UNIFIED IDEOGRAPH-540D |
| 70 | 目 | U+76EE | CJK UNIFIED IDEOGRAPH-76EE |
| 71 | 立 | U+7ACB | CJK UNIFIED IDEOGRAPH-7ACB |
| 72 | 力 | U+529B | CJK UNIFIED IDEOGRAPH-529B |
| 73 | 林 | U+6797 | CJK UNIFIED IDEOGRAPH-6797 |
| 74 | 六 | U+516D | CJK UNIFIED IDEOGRAPH-516D |
| 75 | 引 | U+5F15 | CJK UNIFIED IDEOGRAPH-5F15 |
| 76 | 羽 | U+7FBD | CJK UNIFIED IDEOGRAPH-7FBD |
| 77 | 雲 | U+96F2 | CJK UNIFIED IDEOGRAPH-96F2 |
| 78 | 園 | U+5712 | CJK UNIFIED IDEOGRAPH-5712 |
| 79 | 遠 | U+9060 | CJK UNIFIED IDEOGRAPH-9060 |
| 80 | 何 | U+4F55 | CJK UNIFIED IDEOGRAPH-4F55 |
| 81 | 科 | U+79D1 | CJK UNIFIED IDEOGRAPH-79D1 |
| 82 | 夏 | U+590F | CJK UNIFIED IDEOGRAPH-590F |
| 83 | 家 | U+5BB6 | CJK UNIFIED IDEOGRAPH-5BB6 |
| 84 | 歌 | U+6B4C | CJK UNIFIED IDEOGRAPH-6B4C |
| 85 | 画 | U+753B | CJK UNIFIED IDEOGRAPH-753B |
| 86 | 回 | U+56DE | CJK UNIFIED IDEOGRAPH-56DE |
| 87 | 会 | U+4F1A | CJK UNIFIED IDEOGRAPH-4F1A |
| 88 | 海 | U+6D77 | CJK UNIFIED IDEOGRAPH-6D77 |
| 89 | 絵 | U+7D75 | CJK UNIFIED IDEOGRAPH-7D75 |
| 90 | 外 | U+5916 | CJK UNIFIED IDEOGRAPH-5916 |
| 91 | 角 | U+89D2 | CJK UNIFIED IDEOGRAPH-89D2 |
| 92 | 楽 | U+697D | CJK UNIFIED IDEOGRAPH-697D |
| 93 | 活 | U+6D3B | CJK UNIFIED IDEOGRAPH-6D3B |
| 94 | 間 | U+9593 | CJK UNIFIED IDEOGRAPH-9593 |
| 95 | 丸 | U+4E38 | CJK UNIFIED IDEOGRAPH-4E38 |
| 96 | 岩 | U+5CA9 | CJK UNIFIED IDEOGRAPH-5CA9 |
| 97 | 顔 | U+9854 | CJK UNIFIED IDEOGRAPH-9854 |
| 98 | 汽 | U+6C7D | CJK UNIFIED IDEOGRAPH-6C7D |
| 99 | 記 | U+8A18 | CJK UNIFIED IDEOGRAPH-8A18 |
| 100 | 帰 | U+5E30 | CJK UNIFIED IDEOGRAPH-5E30 |
| 101 | 弓 | U+5F13 | CJK UNIFIED IDEOGRAPH-5F13 |
| 102 | 牛 | U+725B | CJK UNIFIED IDEOGRAPH-725B |
| 103 | 魚 | U+9B5A | CJK UNIFIED IDEOGRAPH-9B5A |
| 104 | 京 | U+4EAC | CJK UNIFIED IDEOGRAPH-4EAC |
| 105 | 強 | U+5F37 | CJK UNIFIED IDEOGRAPH-5F37 |
| 106 | 教 | U+6559 | CJK UNIFIED IDEOGRAPH-6559 |
| 107 | 近 | U+8FD1 | CJK UNIFIED IDEOGRAPH-8FD1 |
| 108 | 兄 | U+5144 | CJK UNIFIED IDEOGRAPH-5144 |
| 109 | 形 | U+5F62 | CJK UNIFIED IDEOGRAPH-5F62 |
| 110 | 計 | U+8A08 | CJK UNIFIED IDEOGRAPH-8A08 |
| 111 | 元 | U+5143 | CJK UNIFIED IDEOGRAPH-5143 |
| 112 | 言 | U+8A00 | CJK UNIFIED IDEOGRAPH-8A00 |
| 113 | 原 | U+539F | CJK UNIFIED IDEOGRAPH-539F |
| 114 | 戸 | U+6238 | CJK UNIFIED IDEOGRAPH-6238 |
| 115 | 古 | U+53E4 | CJK UNIFIED IDEOGRAPH-53E4 |
| 116 | 後 | U+5F8C | CJK UNIFIED IDEOGRAPH-5F8C |
| 117 | 語 | U+8A9E | CJK UNIFIED IDEOGRAPH-8A9E |
| 118 | 工 | U+5DE5 | CJK UNIFIED IDEOGRAPH-5DE5 |
| 119 | 公 | U+516C | CJK UNIFIED IDEOGRAPH-516C |
| 120 | 広 | U+5E83 | CJK UNIFIED IDEOGRAPH-5E83 |
| 121 | 交 | U+4EA4 | CJK UNIFIED IDEOGRAPH-4EA4 |
| 122 | 光 | U+5149 | CJK UNIFIED IDEOGRAPH-5149 |
| 123 | 考 | U+8003 | CJK UNIFIED IDEOGRAPH-8003 |
| 124 | 行 | U+884C | CJK UNIFIED IDEOGRAPH-884C |
| 125 | 高 | U+9AD8 | CJK UNIFIED IDEOGRAPH-9AD8 |
| 126 | 黄 | U+9EC4 | CJK UNIFIED IDEOGRAPH-9EC4 |
| 127 | 合 | U+5408 | CJK UNIFIED IDEOGRAPH-5408 |
| 128 | 谷 | U+8C37 | CJK UNIFIED IDEOGRAPH-8C37 |
| 129 | 国 | U+56FD | CJK UNIFIED IDEOGRAPH-56FD |
| 130 | 黒 | U+9ED2 | CJK UNIFIED IDEOGRAPH-9ED2 |
| 131 | 今 | U+4ECA | CJK UNIFIED IDEOGRAPH-4ECA |
| 132 | 才 | U+624D | CJK UNIFIED IDEOGRAPH-624D |
| 133 | 細 | U+7D30 | CJK UNIFIED IDEOGRAPH-7D30 |
| 134 | 作 | U+4F5C | CJK UNIFIED IDEOGRAPH-4F5C |
| 135 | 算 | U+7B97 | CJK UNIFIED IDEOGRAPH-7B97 |
| 136 | 止 | U+6B62 | CJK UNIFIED IDEOGRAPH-6B62 |
| 137 | 市 | U+5E02 | CJK UNIFIED IDEOGRAPH-5E02 |
| 138 | 矢 | U+77E2 | CJK UNIFIED IDEOGRAPH-77E2 |
| 139 | 姉 | U+59C9 | CJK UNIFIED IDEOGRAPH-59C9 |
| 140 | 思 | U+601D | CJK UNIFIED IDEOGRAPH-601D |
| 141 | 紙 | U+7D19 | CJK UNIFIED IDEOGRAPH-7D19 |
| 142 | 寺 | U+5BFA | CJK UNIFIED IDEOGRAPH-5BFA |
| 143 | 自 | U+81EA | CJK UNIFIED IDEOGRAPH-81EA |
| 144 | 時 | U+6642 | CJK UNIFIED IDEOGRAPH-6642 |
| 145 | 室 | U+5BA4 | CJK UNIFIED IDEOGRAPH-5BA4 |
| 146 | 社 | U+793E | CJK UNIFIED IDEOGRAPH-793E |
| 147 | 弱 | U+5F31 | CJK UNIFIED IDEOGRAPH-5F31 |
| 148 | 首 | U+9996 | CJK UNIFIED IDEOGRAPH-9996 |
| 149 | 秋 | U+79CB | CJK UNIFIED IDEOGRAPH-79CB |
| 150 | 週 | U+9031 | CJK UNIFIED IDEOGRAPH-9031 |
| 151 | 春 | U+6625 | CJK UNIFIED IDEOGRAPH-6625 |
| 152 | 書 | U+66F8 | CJK UNIFIED IDEOGRAPH-66F8 |
| 153 | 少 | U+5C11 | CJK UNIFIED IDEOGRAPH-5C11 |
| 154 | 場 | U+5834 | CJK UNIFIED IDEOGRAPH-5834 |
| 155 | 色 | U+8272 | CJK UNIFIED IDEOGRAPH-8272 |
| 156 | 食 | U+98DF | CJK UNIFIED IDEOGRAPH-98DF |
| 157 | 心 | U+5FC3 | CJK UNIFIED IDEOGRAPH-5FC3 |
| 158 | 新 | U+65B0 | CJK UNIFIED IDEOGRAPH-65B0 |
| 159 | 親 | U+89AA | CJK UNIFIED IDEOGRAPH-89AA |
| 160 | 図 | U+56F3 | CJK UNIFIED IDEOGRAPH-56F3 |
| 161 | 数 | U+6570 | CJK UNIFIED IDEOGRAPH-6570 |
| 162 | 西 | U+897F | CJK UNIFIED IDEOGRAPH-897F |
| 163 | 声 | U+58F0 | CJK UNIFIED IDEOGRAPH-58F0 |
| 164 | 星 | U+661F | CJK UNIFIED IDEOGRAPH-661F |
| 165 | 晴 | U+6674 | CJK UNIFIED IDEOGRAPH-6674 |
| 166 | 切 | U+5207 | CJK UNIFIED IDEOGRAPH-5207 |
| 167 | 雪 | U+96EA | CJK UNIFIED IDEOGRAPH-96EA |
| 168 | 船 | U+8239 | CJK UNIFIED IDEOGRAPH-8239 |
| 169 | 線 | U+7DDA | CJK UNIFIED IDEOGRAPH-7DDA |
| 170 | 前 | U+524D | CJK UNIFIED IDEOGRAPH-524D |
| 171 | 組 | U+7D44 | CJK UNIFIED IDEOGRAPH-7D44 |
| 172 | 走 | U+8D70 | CJK UNIFIED IDEOGRAPH-8D70 |
| 173 | 多 | U+591A | CJK UNIFIED IDEOGRAPH-591A |
| 174 | 体 | U+4F53 | CJK UNIFIED IDEOGRAPH-4F53 |
| 175 | 台 | U+53F0 | CJK UNIFIED IDEOGRAPH-53F0 |
| 176 | 地 | U+5730 | CJK UNIFIED IDEOGRAPH-5730 |
| 177 | 池 | U+6C60 | CJK UNIFIED IDEOGRAPH-6C60 |
| 178 | 知 | U+77E5 | CJK UNIFIED IDEOGRAPH-77E5 |
| 179 | 茶 | U+8336 | CJK UNIFIED IDEOGRAPH-8336 |
| 180 | 昼 | U+663C | CJK UNIFIED IDEOGRAPH-663C |
| 181 | 長 | U+9577 | CJK UNIFIED IDEOGRAPH-9577 |
| 182 | 鳥 | U+9CE5 | CJK UNIFIED IDEOGRAPH-9CE5 |
| 183 | 朝 | U+671D | CJK UNIFIED IDEOGRAPH-671D |
| 184 | 直 | U+76F4 | CJK UNIFIED IDEOGRAPH-76F4 |
| 185 | 通 | U+901A | CJK UNIFIED IDEOGRAPH-901A |
| 186 | 弟 | U+5F1F | CJK UNIFIED IDEOGRAPH-5F1F |
| 187 | 店 | U+5E97 | CJK UNIFIED IDEOGRAPH-5E97 |
| 188 | 点 | U+70B9 | CJK UNIFIED IDEOGRAPH-70B9 |
| 189 | 電 | U+96FB | CJK UNIFIED IDEOGRAPH-96FB |
| 190 | 冬 | U+51AC | CJK UNIFIED IDEOGRAPH-51AC |
| 191 | 当 | U+5F53 | CJK UNIFIED IDEOGRAPH-5F53 |
| 192 | 東 | U+6771 | CJK UNIFIED IDEOGRAPH-6771 |
| 193 | 答 | U+7B54 | CJK UNIFIED IDEOGRAPH-7B54 |
| 194 | 頭 | U+982D | CJK UNIFIED IDEOGRAPH-982D |
| 195 | 同 | U+540C | CJK UNIFIED IDEOGRAPH-540C |
| 196 | 道 | U+9053 | CJK UNIFIED IDEOGRAPH-9053 |
| 197 | 読 | U+8AAD | CJK UNIFIED IDEOGRAPH-8AAD |
| 198 | 内 | U+5185 | CJK UNIFIED IDEOGRAPH-5185 |
| 199 | 南 | U+5357 | CJK UNIFIED IDEOGRAPH-5357 |
| 200 | 肉 | U+8089 | CJK UNIFIED IDEOGRAPH-8089 |
| 201 | 馬 | U+99AC | CJK UNIFIED IDEOGRAPH-99AC |
| 202 | 売 | U+58F2 | CJK UNIFIED IDEOGRAPH-58F2 |
| 203 | 買 | U+8CB7 | CJK UNIFIED IDEOGRAPH-8CB7 |
| 204 | 麦 | U+9EA6 | CJK UNIFIED IDEOGRAPH-9EA6 |
| 205 | 半 | U+534A | CJK UNIFIED IDEOGRAPH-534A |
| 206 | 番 | U+756A | CJK UNIFIED IDEOGRAPH-756A |
| 207 | 父 | U+7236 | CJK UNIFIED IDEOGRAPH-7236 |
| 208 | 風 | U+98A8 | CJK UNIFIED IDEOGRAPH-98A8 |
| 209 | 分 | U+5206 | CJK UNIFIED IDEOGRAPH-5206 |
| 210 | 聞 | U+805E | CJK UNIFIED IDEOGRAPH-805E |
| 211 | 米 | U+7C73 | CJK UNIFIED IDEOGRAPH-7C73 |
| 212 | 歩 | U+6B69 | CJK UNIFIED IDEOGRAPH-6B69 |
| 213 | 母 | U+6BCD | CJK UNIFIED IDEOGRAPH-6BCD |
| 214 | 方 | U+65B9 | CJK UNIFIED IDEOGRAPH-65B9 |
| 215 | 北 | U+5317 | CJK UNIFIED IDEOGRAPH-5317 |
| 216 | 毎 | U+6BCE | CJK UNIFIED IDEOGRAPH-6BCE |
| 217 | 妹 | U+59B9 | CJK UNIFIED IDEOGRAPH-59B9 |
| 218 | 明 | U+660E | CJK UNIFIED IDEOGRAPH-660E |
| 219 | 鳴 | U+9CF4 | CJK UNIFIED IDEOGRAPH-9CF4 |
| 220 | 毛 | U+6BDB | CJK UNIFIED IDEOGRAPH-6BDB |
| 221 | 門 | U+9580 | CJK UNIFIED IDEOGRAPH-9580 |
| 222 | 夜 | U+591C | CJK UNIFIED IDEOGRAPH-591C |
| 223 | 野 | U+91CE | CJK UNIFIED IDEOGRAPH-91CE |
| 224 | 友 | U+53CB | CJK UNIFIED IDEOGRAPH-53CB |
| 225 | 用 | U+7528 | CJK UNIFIED IDEOGRAPH-7528 |
| 226 | 曜 | U+66DC | CJK UNIFIED IDEOGRAPH-66DC |
| 227 | 来 | U+6765 | CJK UNIFIED IDEOGRAPH-6765 |
| 228 | 里 | U+91CC | CJK UNIFIED IDEOGRAPH-91CC |
| 229 | 理 | U+7406 | CJK UNIFIED IDEOGRAPH-7406 |
| 230 | 話 | U+8A71 | CJK UNIFIED IDEOGRAPH-8A71 |

### カタカナ（35字）

```
アイウオキクケコサシスセソテナヌネノヒフホマミムメモヤユヨラリルレワヲ
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | ア | U+30A2 | KATAKANA LETTER A |
| 1 | イ | U+30A4 | KATAKANA LETTER I |
| 2 | ウ | U+30A6 | KATAKANA LETTER U |
| 3 | オ | U+30AA | KATAKANA LETTER O |
| 4 | キ | U+30AD | KATAKANA LETTER KI |
| 5 | ク | U+30AF | KATAKANA LETTER KU |
| 6 | ケ | U+30B1 | KATAKANA LETTER KE |
| 7 | コ | U+30B3 | KATAKANA LETTER KO |
| 8 | サ | U+30B5 | KATAKANA LETTER SA |
| 9 | シ | U+30B7 | KATAKANA LETTER SI |
| 10 | ス | U+30B9 | KATAKANA LETTER SU |
| 11 | セ | U+30BB | KATAKANA LETTER SE |
| 12 | ソ | U+30BD | KATAKANA LETTER SO |
| 13 | テ | U+30C6 | KATAKANA LETTER TE |
| 14 | ナ | U+30CA | KATAKANA LETTER NA |
| 15 | ヌ | U+30CC | KATAKANA LETTER NU |
| 16 | ネ | U+30CD | KATAKANA LETTER NE |
| 17 | ノ | U+30CE | KATAKANA LETTER NO |
| 18 | ヒ | U+30D2 | KATAKANA LETTER HI |
| 19 | フ | U+30D5 | KATAKANA LETTER HU |
| 20 | ホ | U+30DB | KATAKANA LETTER HO |
| 21 | マ | U+30DE | KATAKANA LETTER MA |
| 22 | ミ | U+30DF | KATAKANA LETTER MI |
| 23 | ム | U+30E0 | KATAKANA LETTER MU |
| 24 | メ | U+30E1 | KATAKANA LETTER ME |
| 25 | モ | U+30E2 | KATAKANA LETTER MO |
| 26 | ヤ | U+30E4 | KATAKANA LETTER YA |
| 27 | ユ | U+30E6 | KATAKANA LETTER YU |
| 28 | ヨ | U+30E8 | KATAKANA LETTER YO |
| 29 | ラ | U+30E9 | KATAKANA LETTER RA |
| 30 | リ | U+30EA | KATAKANA LETTER RI |
| 31 | ル | U+30EB | KATAKANA LETTER RU |
| 32 | レ | U+30EC | KATAKANA LETTER RE |
| 33 | ワ | U+30EF | KATAKANA LETTER WA |
| 34 | ヲ | U+30F2 | KATAKANA LETTER WO |

### 数字（8字）

```
23456789
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | 2 | U+0032 | DIGIT TWO |
| 1 | 3 | U+0033 | DIGIT THREE |
| 2 | 4 | U+0034 | DIGIT FOUR |
| 3 | 5 | U+0035 | DIGIT FIVE |
| 4 | 6 | U+0036 | DIGIT SIX |
| 5 | 7 | U+0037 | DIGIT SEVEN |
| 6 | 8 | U+0038 | DIGIT EIGHT |
| 7 | 9 | U+0039 | DIGIT NINE |

### 記号（12字）

```
!$();=?[]^{}
```

| # | 文字 | 符号点 | Unicode 名 |
|---|---|---|---|
| 0 | ! | U+0021 | EXCLAMATION MARK |
| 1 | $ | U+0024 | DOLLAR SIGN |
| 2 | ( | U+0028 | LEFT PARENTHESIS |
| 3 | ) | U+0029 | RIGHT PARENTHESIS |
| 4 | ; | U+003B | SEMICOLON |
| 5 | = | U+003D | EQUALS SIGN |
| 6 | ? | U+003F | QUESTION MARK |
| 7 | [ | U+005B | LEFT SQUARE BRACKET |
| 8 | ] | U+005D | RIGHT SQUARE BRACKET |
| 9 | ^ | U+005E | CIRCUMFLEX ACCENT |
| 10 | { | U+007B | LEFT CURLY BRACKET |
| 11 | } | U+007D | RIGHT CURLY BRACKET |

## 3. 除外した文字と理由

| 文字 | 理由 |
|---|---|
| 0 1 | O/o/о・l/I/ー/一 と紛らわしい |
| I O l o | 1/0/ー と紛らわしい |
| й Й ё Ё | NFD で基底文字＋結合記号に分解される（正規化で破損） |
| А В Е К М Н О Р С Т Х У | ラテン文字と同形 |
| З | 数字 3 と紛らわしい |
| Ъ Ь | 互いに・b と紛らわしい |
| キリル小文字 | 大文字と大きさしか違わない字形が多く手書き転記で誤る |
| が等の濁音・半濁音 | NFD で分解される |
| ぁ ッ 等の小書き文字 | スマートフォンで入力しにくく、通常字と紛らわしい |
| へ ヘ | ひらがな・カタカナが同形 |
| り | リ と紛らわしい |
| ツ ン | シ・ソ と紛らわしい |
| カ エ ニ ロ タ ハ ト | 漢字 力 工 二 口 夕 八 卜 と同形 |
| チ | 漢字 千 と紛らわしい（千も除外済みだが念のため） |
| 一 十 千 入 玉 太 刀 万 午 | ー/+/チ/人/王/大/力/方/牛 と紛らわしい |
| ' " \` | iOS のスマート句読点で別文字に変換される |
| - . | -- が — に、... が … に自動変換される／長音・文末と紛らわしい |
| \ | 日本語環境で ¥ と表示される |
| < > & | HTML でエスケープ対象 |
| # @ | SNS・チャットでハッシュタグ・メンションとして解釈される |
| * _ ~ \| | Markdown 装飾として消える／| は l と紛らわしい |
| + % | URL エンコードで変化する |
| : , / | 区切り文字として予約（: はヘッダ区切り）／チャットでのコマンド解釈 |
| 空白・改行 | 折り返しで挿入されるため復号時に無視する |

## 4. 正規化規則

| 対象 | 規則 | 理由 |
|---|---|---|
| 暗号文（復号時の入力） | NFKC 正規化 → 空白・改行・ゼロ幅文字（U+200B, U+FEFF, U+3000, U+00A0 等）を除去 | 全角英数・改行折り返し・コピー時の混入に耐えるため。使用文字自体は NFKC 不変なので破損しない |
| 平文（暗号化する本文） | **正規化しない**。UTF-8 にそのまま変換 | 原文を1符号点も変えずに復元するため（異体字セレクタ、互換漢字、結合濁点も保持） |
| パスフレーズ | NFC 正規化してから UTF-8 | 端末・IME の違いで同じ見た目の文字列が別バイト列になるのを防ぐ |
| フィンガープリント・回復コード | NFKC → 大文字化 → 区切り（空白・`-`）除去 | 読み上げ・手書き転記の揺れを吸収 |

## 5. 変換規則（表現層）

```
frame  = len(data):4 | data | CRC32(len|data):4 | 0x00 詰め（16の倍数まで）
seed   = 8 バイトの乱数（公開。外観を変えるためだけに使う）

1. 配列変換   : frame を 16 バイトのブロックに分け、seed 由来の置換 π で並べ替え
               out[i] = block[π(i)]    （復号: block[π(i)] = out[i]）
2. 文字表     : 各体系の文字表を seed 由来の置換でシャッフル
3. 体系予定表 : 文字位置 i ごとに体系 S(i) ∈ {7体系} を seed 由来の乱数で決定
4. 混合基数   : 各ブロックを 128 ビット整数 n とみなし、位置 i で
                 n, d = divmod(n, 基数(S(i)));  文字 = 文字表[S(i)][d]
               を、基数の積が 2^128 以上になるまで繰り返す
               （1ブロックの文字数は予定表だけで決まり、データに依存しない）
5. 出力       : 'PG1:' + 固定表で符号化した seed + 本文

SeedStream(seed, label) = SHA-256(label | 0x00 | seed | counter) の連結
乱数整数は棄却法（剰余バイアスなし）、置換は Fisher–Yates
```

**この層に秘密は一切ありません。** 規則・seed・文字表をすべて知られても、機密性と完全性は暗号層
（AEAD）が担保します。CRC32 は転送中の文字化け検出用で、改ざん検知ではありません。

### 逆変換の存在

| 変換 | 逆変換 | 検証テスト |
|---|---|---|
| UTF-8 化 | UTF-8 復号（strict） | `test_2_correct_key_restores_exactly`, `test_6_7_all_samples_byte_exact` |
| Padmé パディング | 長さフィールドで切り出し | `test_length_padding_buckets` ほか |
| AEAD 暗号化 | AEAD 復号（認証成功時のみ） | `test_2_*`, `test_4_*` |
| ブロック並べ替え | 逆置換 | `test_permutation_is_bijection`, `test_roundtrip_*` |
| 混合基数符号化 | 混合基数復号（範囲検査付き） | `test_roundtrip_lengths`, `test_long_data_roundtrip` |
| 改行・空白の挿入 | 除去 | `test_survives_wrapping_spaces_and_fullwidth` |

## 6. 出力例

同じ平文「こんにちは」を2回暗号化した例（方式B）:

```
PG1:Пヲ木ケ{よGkГちa線Ы角{リLpGZS右書Ч]56}岩3n!Б^9イ
イ994国半4母!魚ほ力来!ろユjゆ近ユ;東8БほШ34Л町29原7=き鳴サЯヨ
ЫИГう}ЭzЛちY{ケ=[L$d{顔VコЯイ2やナ]山ア6回ネ木85Л2}すろ
И絵=きjИd社Э7[ЖEkrアПЛП9ヌえ]てき来売Д2か4野糸ふセcЫ=場G
るГつイらホv63ほ4る35La2П兄8羽ち2絵$6止9$z{ルYおd]け!]6
Жわ羽文$^6r母地まう二た林7ナ中知森ЮuUL[$Пル父ネケ{モ時8?=オレ=
5}YЛD答934るコ;^海ПノyЭ青g声シ6Я9[Ж考Щつ}や少Шふウフ$Yヒ
n図羽ア3Ю交アЫ9め?LVЫねふをほか雨ム
```

```
PG1:Цケ牛サ]にrcЧなx五!Я2ラよ?5ИテわЯ$6場思ち;Hお}=2答ユ
Ыマみ}4(場]ひK!XПЯ{3遠Q妹サ首И=うわ^イЮЧ九気あモ}くリほП78
帰キRДほ)Ыaソ方4!フ)f6もЭ}}七F6Ы組寺JモすしアラeЩアЭ晴kノ先
るЩシ2ШLWЧ3hすU]けnШ{N^Ю5セ回古5番Ф8や^Г雪正ク{Ю!e8の
ЖЩ後Б走Cみほメ3n73?ЭЩ9Щ土きワGЭ87心オ4ヌ星5Фヨ3ナ9地ろЦ3
=QモD3ふ]6ヌ7Юヲ下ヤV68Д4オをん来!j8方Tセ9y林ЯんxよФ五23
b9大hЭ半sИ土ねフЯ金ノ3魚]園ソ{ヤ元算ほちフ$メほスさx丸2Ж組5や5Э
林夕m]風?形6ЧЯユミШb9k=3n(風かんRヨY林
```
