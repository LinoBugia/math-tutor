/*
 * Sample data of the prototype. Everything here is invented: sheets, exercises,
 * the account name and the sessions. The tutor in these examples asks and gives
 * hints; no text names a result of an exercise.
 *
 * Formulas are MathML, which browsers typeset on their own.
 */
(function (root) {
  "use strict";

  const m = (inner) => `<math>${inner}</math>`;
  const n = (v) => `<mn>${v}</mn>`;
  const i = (v) => `<mi>${v}</mi>`;
  const o = (v) => `<mo>${v}</mo>`;
  const sq = (base, exp) => `<msup>${base}${exp}</msup>`;
  const fr = (num, den) => `<mfrac>${num}${den}</mfrac>`;
  const unit = (u) => `<mspace width="0.25em"></mspace><mi mathvariant="normal">${u}</mi>`;

  const SHEETS = [
    {
      id: "linear",
      title: "Equations and fractions — sheet 4",
      date: "Nov 17, 2026",
      exercises: [
        {
          id: "linear-1",
          number: 1,
          title: "Linear equations",
          parts: [
            { id: "1a", label: "a", prompt: "Find x.",
              math: m(n(3) + i("x") + o("−") + n(5) + o("=") + n(16)), conversation: true },
            { id: "1b", label: "b", prompt: "Find x.",
              math: m(n(4) + o("(") + i("x") + o("+") + n(2) + o(")") + o("=") + n(2) + i("x") + o("+") + n(18)) },
            { id: "1c", label: "c", prompt: "Find x.",
              math: m(fr(i("x"), n(3)) + o("+") + n(2) + o("=") + n(7)) },
          ],
        },
        {
          id: "linear-2",
          number: 2,
          title: "Quadratic terms",
          parts: [
            { id: "2a", label: "a", prompt: "Factor the left side and find every x that fits.",
              math: m(sq(i("x"), n(2)) + o("−") + n(5) + i("x") + o("+") + n(6) + o("=") + n(0)) },
            { id: "2b", label: "b", prompt: "Find the vertex of the graph of f.",
              math: m(i("f") + o("(") + i("x") + o(")") + o("=") + sq(i("x"), n(2)) + o("−") + n(4) + i("x") + o("+") + n(1)) },
          ],
        },
        {
          id: "linear-3",
          number: 3,
          title: "Fractions",
          parts: [
            { id: "3a", label: "a", prompt: "Write as one fraction in lowest terms.",
              math: m(fr(n(3), n(4)) + o("+") + fr(n(5), n(6))) },
            { id: "3b", label: "b", prompt: "Write as one fraction in lowest terms.",
              math: m(fr(n(2), n(3)) + o("·") + fr(n(9), n(4))) },
          ],
        },
      ],
    },
    {
      id: "powers",
      title: "Powers and roots — homework",
      date: "Nov 10, 2026",
      exercises: [
        {
          id: "powers-1",
          number: 1,
          title: "Roots",
          parts: [
            { id: "p1a", label: "a", prompt: "Simplify.", math: m(`<msqrt>${n(48)}</msqrt>`) },
            { id: "p1b", label: "b", prompt: "Simplify.", math: m(`<msqrt>${n(75)}</msqrt>` + o("+") + `<msqrt>${n(12)}</msqrt>`) },
          ],
        },
        {
          id: "powers-2",
          number: 2,
          title: "Powers",
          parts: [
            { id: "p2a", label: "a", prompt: "Write as a single power.", math: m(sq(n(2), n(3)) + o("·") + sq(n(2), n(4))) },
            { id: "p2b", label: "b", prompt: "Write as a single power.", math: m(sq(`<mrow>${o("(")}${sq(i("a"), n(2))}${o(")")}</mrow>`, n(3))) },
          ],
        },
      ],
    },
  ];

  /* A sheet read from a photo, where two parts were not read reliably: the page names them with a fixed sentence. */
  const UNCERTAIN_SHEET = {
    id: "geometry",
    title: "Geometry — photo of page 12",
    date: "Nov 18, 2026",
    exercises: [
      {
        id: "geometry-1",
        number: 1,
        title: "Areas",
        parts: [
          { id: "g1a", label: "a", prompt: "A rectangle has the sides 4 cm and 7 cm. Find its area.", math: "" },
          { id: "g1b", label: "b", prompt: "A triangle has the base 6 cm and the height", math: m(i("h") + o("=") + n("4.5") + unit("cm")), uncertain: true },
          { id: "g1c", label: "c", prompt: "Find the area of a circle with radius", math: m(i("r") + o("=") + n(3) + unit("cm")), uncertain: true },
        ],
      },
    ],
  };

  const SESSIONS = [
    { date: "Nov 18, 2026 · 16:40", sheet: SHEETS[0].title, part: "Exercise 1 · part a",
      last: "Tutor: Which of the two would you undo first, and why?", state: "Open" },
    { date: "Nov 17, 2026 · 18:05", sheet: SHEETS[0].title, part: "Exercise 3 · part a",
      last: "You: so the denominators have to match first?", state: "Ended after silence" },
    { date: "Nov 10, 2026 · 15:20", sheet: SHEETS[1].title, part: "Exercise 1 · part a",
      last: "Tutor: Can you find a square number that divides 48?", state: "Connection lost" },
  ];

  /* The conversation on part 1a. */
  const THREAD_1A = [
    { role: "assistant", text: "Hi! I'm your tutor. Write to me once you have a question about the exercise — I'll take a look at what's on your canvas." },
    { role: "user", text: "I don't know where to start." },
    { role: "assistant", text: "Look at the left side. Which two operations act on x?" },
    { role: "user", text: "Times 3 and minus 5." },
    { role: "assistant", text: "Good. Which of the two would you undo first, and why?" },
  ];

  /* What was said in voice mode on part 1a, shown as captions and later in the history. */
  const SPOKEN_1A = [
    { role: "assistant", text: "Take your time. What do you see on the left side?", spoken: true },
    { role: "user", text: "There is a three in front of the x.", spoken: true },
    { role: "assistant", text: "Right. What does that three do to x?", spoken: true },
  ];

  /* The message a learner sends in the samples, and the tutor's reply: a question. */
  const SENT_SAMPLE = "Can I start with the minus 5?";
  const REPLY = "Good question. What do you expect to see if you try it — and does it keep both sides equal?";

  /* The same for part b. */
  const SPOKEN_1B = [
    { role: "assistant", text: "Take your time. What do you see on the left side?", spoken: true },
    { role: "user", text: "A four in front of the bracket.", spoken: true },
    { role: "assistant", text: "Right. What does that four do to the bracket?", spoken: true },
  ];

  const SYMBOLS = [
    { glyph: "+", name: "Plus", explanation: "Adds two numbers or terms." },
    { glyph: "−", name: "Minus", explanation: "Subtracts the second number or term from the first." },
    { glyph: "·", name: "Times", explanation: "Multiplies two numbers or terms." },
    { glyph: "÷", name: "Divided by", explanation: "Divides the first number or term by the second." },
    { glyph: "=", name: "Equals", explanation: "Both sides have the same value." },
    { glyph: "√", name: "Square root",
      explanation: "The square root of a number is the non-negative number that, multiplied by itself, gives that number." },
    { glyph: "x²", name: "Square", explanation: "A number multiplied by itself." },
    { glyph: "π", name: "Pi", explanation: "The ratio of a circle's circumference to its diameter." },
    { glyph: "( )", name: "Brackets", explanation: "What stands inside is worked out first." },
    { glyph: "a/b", name: "Fraction", explanation: "The top number divided by the bottom number." },
  ];

  root.PROTOTYPE_DATA = {
    account: "learner01",
    SHEETS,
    UNCERTAIN_SHEET,
    SESSIONS,
    THREAD_1A,
    SPOKEN_1A,
    SPOKEN: { a: SPOKEN_1A, b: SPOKEN_1B },
    SYMBOLS,
    SENT_SAMPLE,
    REPLY,
    voiceIdleSeconds: 8,
  };
})(typeof window !== "undefined" ? window : globalThis);
