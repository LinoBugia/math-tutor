"""Topic classes derived from the category research (order 42).

This module holds the class system and nothing else: the superclasses
(`oberklassen`), the topic classes (`themenklassen`) and the bilingual display
texts.  `build.py` turns it into `themenklassen.json` together with the
evidence counts; `mapping.py` says which source line lands in which class.

Naming: identifiers and comments are English (CLAUDE.md, language convention
of 2026-09-11).  The JSON field names and the class ids follow order 42 and
the existing data files in this tree, which are German.
"""

# The superclasses.  Order 42 §6.1.4 requires between 8 and 14 of them; there
# are 10.  `kern` names the topic class that receives a source line whose
# title names the whole area and no single object in it ("Analysis I",
# "Geometrie", "Statistik").  Without that rule such lines would either
# invent a strand class or be thrown away; both would be worse.
OBERKLASSEN = [
    {
        "id": "zahlen-und-groessen",
        "label": {"de": "Zahlen und Größen", "en": "Numbers and quantities"},
        "beschreibung": {
            "de": "Zahlen, das Rechnen mit ihnen und die Größen, die damit gemessen werden.",
            "en": "Numbers, calculating with them, and the quantities they measure.",
        },
        "kern": "zahlen-und-rechenoperationen",
    },
    {
        "id": "algebra",
        "label": {"de": "Algebra", "en": "Algebra"},
        "beschreibung": {
            "de": "Terme mit Variablen, Gleichungen, Ungleichungen und ihre Lösungsmengen.",
            "en": "Terms with variables, equations, inequalities and their solution sets.",
        },
        "kern": "terme-und-umformungen",
    },
    {
        "id": "funktionen",
        "label": {"de": "Funktionen", "en": "Functions"},
        "beschreibung": {
            "de": "Zuordnungen zwischen Größen, ihre Graphen und die einzelnen Funktionsklassen.",
            "en": "Mappings between quantities, their graphs, and the individual families of functions.",
        },
        "kern": "funktionsbegriff-und-darstellung",
    },
    {
        "id": "analysis",
        "label": {"de": "Analysis", "en": "Calculus and analysis"},
        "beschreibung": {
            "de": "Grenzwert, Ableitung, Integral und alles, was darauf aufbaut.",
            "en": "Limits, derivatives, integrals and everything built on them.",
        },
        "kern": "differentialrechnung",
    },
    {
        "id": "geometrie",
        "label": {"de": "Geometrie", "en": "Geometry"},
        "beschreibung": {
            "de": "Figuren und Körper, ihre Maße, ihre Lage zueinander und ihre Beschreibung in Koordinaten.",
            "en": "Figures and solids, their measures, how they lie relative to one another, and how coordinates describe them.",
        },
        "kern": "figuren-koerper-und-lagebeziehungen",
    },
    {
        "id": "lineare-algebra",
        "label": {"de": "Lineare Algebra", "en": "Linear algebra"},
        "beschreibung": {
            "de": "Matrizen, Vektorräume und lineare Abbildungen als eigene Gegenstände, nicht als Hilfsmittel der Geometrie.",
            "en": "Matrices, vector spaces and linear maps as objects in their own right, not as tools of geometry.",
        },
        "kern": "matrizen-und-determinanten",
    },
    {
        "id": "stochastik",
        "label": {"de": "Stochastik", "en": "Probability and statistics"},
        "beschreibung": {
            "de": "Daten auswerten, Wahrscheinlichkeiten berechnen, aus Stichproben schließen.",
            "en": "Evaluating data, computing probabilities, drawing conclusions from samples.",
        },
        "kern": "wahrscheinlichkeitsrechnung",
    },
    {
        "id": "grundlagen-und-strukturen",
        "label": {"de": "Grundlagen und Strukturen", "en": "Foundations and structures"},
        "beschreibung": {
            "de": "Logik, Mengen, Zahlentheorie, algebraische Strukturen und diskrete Objekte wie Graphen.",
            "en": "Logic, sets, number theory, algebraic structures and discrete objects such as graphs.",
        },
        "kern": "logik-und-beweise",
    },
    {
        "id": "numerik-und-optimierung",
        "label": {"de": "Numerik und Optimierung", "en": "Numerics and optimisation"},
        "beschreibung": {
            "de": "Näherungsweise rechnen, den Fehler dabei beherrschen und das Beste unter Nebenbedingungen suchen.",
            "en": "Computing approximately, keeping the error under control, and searching for the best solution under constraints.",
        },
        "kern": "numerische-verfahren",
    },
    {
        "id": "angewandte-mathematik",
        "label": {"de": "Angewandte Mathematik", "en": "Applied mathematics"},
        "beschreibung": {
            "de": "Sachgebiete, die in den Quellen als eigener Stoff geführt werden: Finanzmathematik und Mechanik.",
            "en": "Application areas the sources carry as subject matter of their own: financial mathematics and mechanics.",
        },
        "kern": "mechanik-und-bewegung",
    },
]

# The topic classes.  `oberklasse` points into OBERKLASSEN.
THEMENKLASSEN = [
    # --- zahlen-und-groessen -------------------------------------------------
    {
        "id": "zahlen-und-rechenoperationen",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Zahlen und Rechenoperationen", "en": "Numbers and arithmetic operations"},
        "beschreibung": {
            "de": "Natürliche und ganze Zahlen, Zählen, Stellenwert, die vier Grundrechenarten und die Regeln, nach denen sie verknüpft werden; dazu Zahlbereiche, Rundung, Schätzung und die Normalform.",
            "en": "Natural numbers and integers, counting, place value, the four basic operations and the rules that combine them; also number sets, rounding, estimation and standard form.",
        },
    },
    {
        "id": "bruch-und-dezimalzahlen",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Bruch- und Dezimalzahlen", "en": "Fractions and decimals"},
        "beschreibung": {
            "de": "Brüche, gemischte Zahlen, Dezimalschreibweise und das Rechnen mit rationalen Zahlen.",
            "en": "Fractions, mixed numbers, decimal notation and calculating with rational numbers.",
        },
    },
    {
        "id": "potenzen-und-wurzeln",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Potenzen und Wurzeln", "en": "Powers and roots"},
        "beschreibung": {
            "de": "Potenzen mit ganzen und rationalen Exponenten, Quadrat- und n-te Wurzeln, Quadratzahlen und Wurzelterme.",
            "en": "Powers with integer and rational exponents, square and nth roots, square numbers and surd expressions.",
        },
    },
    {
        "id": "verhaeltnis-und-proportionalitaet",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Verhältnis und Proportionalität", "en": "Ratio and proportionality"},
        "beschreibung": {
            "de": "Verhältnisse, Anteile, direkte und indirekte Proportionalität, Dreisatz und Maßstab als Zahlbeziehung.",
            "en": "Ratios, shares, direct and inverse proportion, unitary method, and scale as a numerical relation.",
        },
    },
    {
        "id": "prozent-und-zinsrechnung",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Prozent- und Zinsrechnung", "en": "Percentages and interest"},
        "beschreibung": {
            "de": "Prozentwert, Prozentsatz, Grundwert, prozentuale Zu- und Abnahme sowie einfache Zinsrechnung.",
            "en": "Percentage value, rate and base, percentage increase and decrease, and simple interest.",
        },
    },
    {
        "id": "groessen-und-einheiten",
        "oberklasse": "zahlen-und-groessen",
        "label": {"de": "Größen und Einheiten", "en": "Quantities and units"},
        "beschreibung": {
            "de": "Länge, Masse, Zeit, Geld und andere Größen: messen, schätzen, umrechnen und mit Einheiten rechnen.",
            "en": "Length, mass, time, money and other quantities: measuring, estimating, converting and calculating with units.",
        },
    },
    # --- algebra -------------------------------------------------------------
    {
        "id": "terme-und-umformungen",
        "oberklasse": "algebra",
        "label": {"de": "Terme und Umformungen", "en": "Expressions and rearrangement"},
        "beschreibung": {
            "de": "Terme mit Variablen aufstellen, zusammenfassen, ausmultiplizieren, faktorisieren; Bruchterme, Polynome und das Umstellen von Formeln.",
            "en": "Writing, collecting, expanding and factorising expressions with variables; algebraic fractions, polynomials, and rearranging formulae.",
        },
    },
    {
        "id": "gleichungen-und-ungleichungen",
        "oberklasse": "algebra",
        "label": {"de": "Gleichungen und Ungleichungen", "en": "Equations and inequalities"},
        "beschreibung": {
            "de": "Lineare, quadratische, Bruch- und Wurzelgleichungen sowie Ungleichungen: aufstellen, lösen, Lösungsmenge angeben.",
            "en": "Linear, quadratic, fractional and radical equations as well as inequalities: setting them up, solving them, stating the solution set.",
        },
    },
    {
        "id": "lineare-gleichungssysteme",
        "oberklasse": "algebra",
        "label": {"de": "Lineare Gleichungssysteme", "en": "Systems of linear equations"},
        "beschreibung": {
            "de": "Mehrere lineare Gleichungen mit mehreren Unbekannten, ihre Lösungsverfahren und ihre Lösbarkeit.",
            "en": "Several linear equations in several unknowns, the methods that solve them, and when they are solvable.",
        },
    },
    {
        "id": "komplexe-zahlen",
        "oberklasse": "algebra",
        "label": {"de": "Komplexe Zahlen", "en": "Complex numbers"},
        "beschreibung": {
            "de": "Die imaginäre Einheit, Real- und Imaginärteil, Betrag und Argument, Gaußsche Zahlenebene und das Rechnen darin.",
            "en": "The imaginary unit, real and imaginary parts, modulus and argument, the complex plane and arithmetic in it.",
        },
    },
    # --- funktionen ----------------------------------------------------------
    {
        "id": "funktionsbegriff-und-darstellung",
        "oberklasse": "funktionen",
        "label": {"de": "Funktionsbegriff und Darstellung", "en": "The function concept and its representations"},
        "beschreibung": {
            "de": "Funktionale Zusammenhänge erkennen und beschreiben: Zuordnung, Definitions- und Wertebereich, Graph, Tabelle, Term, Umkehrfunktion und allgemeine Funktionseigenschaften.",
            "en": "Recognising and describing functional relationships: mapping, domain and range, graph, table, formula, inverse function and general properties of functions.",
        },
    },
    {
        "id": "lineare-und-quadratische-funktionen",
        "oberklasse": "funktionen",
        "label": {"de": "Lineare und quadratische Funktionen", "en": "Linear and quadratic functions"},
        "beschreibung": {
            "de": "Geraden und Parabeln: Steigung, Achsenabschnitt, Scheitel, Nullstellen und die zugehörigen Modelle.",
            "en": "Straight lines and parabolas: gradient, intercept, vertex, roots and the models built from them.",
        },
    },
    {
        "id": "polynom-und-rationale-funktionen",
        "oberklasse": "funktionen",
        "label": {"de": "Ganzrationale und gebrochenrationale Funktionen", "en": "Polynomial and rational functions"},
        "beschreibung": {
            "de": "Funktionen höheren Grades und Quotienten von Polynomen: Nullstellen, Pole, Asymptoten, Definitionslücken und Kurvenverlauf.",
            "en": "Functions of higher degree and quotients of polynomials: roots, poles, asymptotes, gaps in the domain and the shape of the curve.",
        },
    },
    {
        "id": "exponential-und-logarithmusfunktionen",
        "oberklasse": "funktionen",
        "label": {"de": "Exponential- und Logarithmusfunktionen", "en": "Exponential and logarithmic functions"},
        "beschreibung": {
            "de": "Exponentielles Wachstum und exponentieller Zerfall, die e-Funktion, Logarithmen und die Umkehrung zwischen beiden.",
            "en": "Exponential growth and decay, the natural exponential function, logarithms and the inverse relation between them.",
        },
    },
    {
        "id": "trigonometrische-funktionen",
        "oberklasse": "funktionen",
        "label": {"de": "Trigonometrische Funktionen", "en": "Trigonometric functions"},
        "beschreibung": {
            "de": "Sinus, Kosinus und Tangens als Funktionen: Periode, Amplitude, Phasenverschiebung, Graphen und trigonometrische Gleichungen.",
            "en": "Sine, cosine and tangent as functions: period, amplitude, phase shift, graphs and trigonometric equations.",
        },
    },
    # --- analysis ------------------------------------------------------------
    {
        "id": "folgen-reihen-und-grenzwerte",
        "oberklasse": "analysis",
        "label": {"de": "Folgen, Reihen und Grenzwerte", "en": "Sequences, series and limits"},
        "beschreibung": {
            "de": "Zahlenfolgen, unendliche Summen, Konvergenz und Divergenz, Grenzwerte von Folgen und Funktionen, Stetigkeit und Potenzreihen.",
            "en": "Sequences of numbers, infinite sums, convergence and divergence, limits of sequences and functions, continuity and power series.",
        },
    },
    {
        "id": "differentialrechnung",
        "oberklasse": "analysis",
        "label": {"de": "Differentialrechnung", "en": "Differential calculus"},
        "beschreibung": {
            "de": "Ableitung und Ableitungsregeln, Tangente und Änderungsrate, Monotonie, Extrem- und Wendestellen und die vollständige Kurvendiskussion.",
            "en": "The derivative and the rules of differentiation, tangents and rates of change, monotonicity, extrema and points of inflection, and full curve sketching.",
        },
    },
    {
        "id": "integralrechnung",
        "oberklasse": "analysis",
        "label": {"de": "Integralrechnung", "en": "Integral calculus"},
        "beschreibung": {
            "de": "Stammfunktion, bestimmtes und unbestimmtes Integral, Integrationsverfahren sowie Flächen-, Volumen- und Mittelwertberechnung damit.",
            "en": "Antiderivatives, definite and indefinite integrals, methods of integration, and the areas, volumes and mean values computed with them.",
        },
    },
    {
        "id": "differentialgleichungen",
        "oberklasse": "analysis",
        "label": {"de": "Differentialgleichungen", "en": "Differential equations"},
        "beschreibung": {
            "de": "Gewöhnliche und partielle Differentialgleichungen, ihre Lösungsverfahren, Systeme davon und Anfangs- und Randbedingungen.",
            "en": "Ordinary and partial differential equations, the methods that solve them, systems of them, and initial and boundary conditions.",
        },
    },
    {
        "id": "mehrdimensionale-analysis",
        "oberklasse": "analysis",
        "label": {"de": "Mehrdimensionale Analysis", "en": "Multivariable calculus"},
        "beschreibung": {
            "de": "Funktionen mehrerer Veränderlicher: partielle Ableitungen, Gradient, Extrema unter Nebenbedingungen, Mehrfach- und Gebietsintegrale.",
            "en": "Functions of several variables: partial derivatives, the gradient, constrained extrema, multiple and domain integrals.",
        },
    },
    {
        "id": "vektoranalysis",
        "oberklasse": "analysis",
        "label": {"de": "Vektoranalysis", "en": "Vector calculus"},
        "beschreibung": {
            "de": "Vektorfelder: Divergenz, Rotation, Laplaceoperator, Kurven- und Flächenintegrale und die Integralsätze.",
            "en": "Vector fields: divergence, curl, the Laplace operator, line and surface integrals, and the integral theorems.",
        },
    },
    {
        "id": "funktionentheorie",
        "oberklasse": "analysis",
        "label": {"de": "Funktionentheorie", "en": "Complex analysis"},
        "beschreibung": {
            "de": "Analysis im Komplexen: holomorphe Funktionen, komplexe Integration, Laurent-Reihen, Residuen und konforme Abbildungen.",
            "en": "Calculus over the complex numbers: holomorphic functions, complex integration, Laurent series, residues and conformal maps.",
        },
    },
    {
        "id": "analytische-grundlagen-und-raeume",
        "oberklasse": "analysis",
        "label": {"de": "Grundlagen der Analysis und Räume", "en": "Foundations of analysis and spaces"},
        "beschreibung": {
            "de": "Das Fundament, auf dem die Analysis steht: Körper- und Ordnungsaxiome, Vollständigkeit, Supremum und Infimum, metrische und normierte Räume.",
            "en": "The ground analysis stands on: field and order axioms, completeness, supremum and infimum, metric and normed spaces.",
        },
    },
    {
        "id": "integraltransformationen",
        "oberklasse": "analysis",
        "label": {"de": "Integraltransformationen", "en": "Integral transforms"},
        "beschreibung": {
            "de": "Fourier-Reihen, Fourier- und Laplace-Transformation und ihr Gebrauch beim Lösen von Differentialgleichungen.",
            "en": "Fourier series, the Fourier and Laplace transforms, and how they are used to solve differential equations.",
        },
    },
    # --- geometrie -----------------------------------------------------------
    {
        "id": "figuren-koerper-und-lagebeziehungen",
        "oberklasse": "geometrie",
        "label": {"de": "Figuren, Körper und Lagebeziehungen", "en": "Figures, solids and positional relations"},
        "beschreibung": {
            "de": "Ebene Figuren und räumliche Körper benennen, ordnen und konstruieren; Winkel, Symmetrie, Kreissätze, Ortslinien und die Lage von Geraden und Ebenen zueinander.",
            "en": "Naming, classifying and constructing plane figures and solids; angles, symmetry, circle theorems, loci, and how lines and planes lie relative to one another.",
        },
    },
    {
        "id": "umfang-flaeche-und-volumen",
        "oberklasse": "geometrie",
        "label": {"de": "Umfang, Flächeninhalt und Volumen", "en": "Perimeter, area and volume"},
        "beschreibung": {
            "de": "Längen, Flächeninhalte, Oberflächen und Rauminhalte berechnen — von Rechteck und Dreieck bis Kreis, Prisma, Zylinder, Pyramide, Kegel und Kugel.",
            "en": "Computing lengths, areas, surface areas and volumes — from rectangle and triangle to circle, prism, cylinder, pyramid, cone and sphere.",
        },
    },
    {
        "id": "kongruenz-aehnlichkeit-und-abbildungen",
        "oberklasse": "geometrie",
        "label": {"de": "Kongruenz, Ähnlichkeit und Abbildungen", "en": "Congruence, similarity and transformations"},
        "beschreibung": {
            "de": "Deckungsgleiche und ähnliche Figuren, Strahlensätze, zentrische Streckung, Spiegelung, Drehung, Verschiebung und Maßstabszeichnungen.",
            "en": "Congruent and similar figures, intercept theorems, dilation, reflection, rotation, translation and scale drawings.",
        },
    },
    {
        "id": "trigonometrie-und-dreiecksberechnung",
        "oberklasse": "geometrie",
        "label": {"de": "Trigonometrie und Dreiecksberechnung", "en": "Trigonometry and triangle calculation"},
        "beschreibung": {
            "de": "Rechnen im Dreieck: Satz des Pythagoras, Sinus, Kosinus und Tangens am rechtwinkligen Dreieck, Sinus- und Kosinussatz, Bogenmaß.",
            "en": "Calculating in triangles: the Pythagorean theorem, sine, cosine and tangent in the right triangle, the sine and cosine rules, radian measure.",
        },
    },
    {
        "id": "koordinatengeometrie",
        "oberklasse": "geometrie",
        "label": {"de": "Koordinatengeometrie", "en": "Coordinate geometry"},
        "beschreibung": {
            "de": "Punkte, Geraden und Kreise im Koordinatensystem: Steigung, Achsenabschnitt, Geradengleichung, Abstand, Mittelpunkt, Parallelität und Orthogonalität.",
            "en": "Points, lines and circles in the coordinate system: gradient, intercept, the equation of a line, distance, midpoint, parallelism and perpendicularity.",
        },
    },
    {
        "id": "vektoren-und-geometrie-im-raum",
        "oberklasse": "geometrie",
        "label": {"de": "Vektoren und Geometrie im Raum", "en": "Vectors and geometry in space"},
        "beschreibung": {
            "de": "Vektoren als Pfeile im Anschauungsraum: Betrag, Skalar- und Vektorprodukt, Geraden- und Ebenengleichungen, Schnitt, Abstand und Winkel im Raum.",
            "en": "Vectors as arrows in ordinary space: magnitude, dot and cross product, equations of lines and planes, intersections, distances and angles in space.",
        },
    },
    # --- lineare-algebra -----------------------------------------------------
    {
        "id": "matrizen-und-determinanten",
        "oberklasse": "lineare-algebra",
        "label": {"de": "Matrizen und Determinanten", "en": "Matrices and determinants"},
        "beschreibung": {
            "de": "Matrizen als Rechengegenstand: Addition und Multiplikation, Inverse, Transponierte, Rang, Determinante und das Gaußverfahren.",
            "en": "Matrices as objects of calculation: addition and multiplication, inverse, transpose, rank, determinant and Gaussian elimination.",
        },
    },
    {
        "id": "vektorraeume-und-lineare-abbildungen",
        "oberklasse": "lineare-algebra",
        "label": {"de": "Vektorräume und lineare Abbildungen", "en": "Vector spaces and linear maps"},
        "beschreibung": {
            "de": "Vektorräume und Unterräume, lineare Unabhängigkeit, Basis und Dimension, lineare Abbildungen, Kern und Bild, Basiswechsel und Quotientenräume.",
            "en": "Vector spaces and subspaces, linear independence, basis and dimension, linear maps, kernel and image, change of basis and quotient spaces.",
        },
    },
    {
        "id": "eigenwerte-und-normalformen",
        "oberklasse": "lineare-algebra",
        "label": {"de": "Eigenwerte und Normalformen", "en": "Eigenvalues and normal forms"},
        "beschreibung": {
            "de": "Eigenwerte und Eigenvektoren, charakteristisches und Minimalpolynom, Diagonalisierung, Jordansche Normalform und Singulärwertzerlegung.",
            "en": "Eigenvalues and eigenvectors, characteristic and minimal polynomials, diagonalisation, Jordan normal form and singular value decomposition.",
        },
    },
    {
        "id": "skalarprodukt-und-bilinearformen",
        "oberklasse": "lineare-algebra",
        "label": {"de": "Skalarprodukt und Bilinearformen", "en": "Inner products and bilinear forms"},
        "beschreibung": {
            "de": "Skalarprodukträume, Orthogonalität und Gram-Schmidt, Bilinear- und Sesquilinearformen, quadratische Formen und Hauptachsentransformation.",
            "en": "Inner product spaces, orthogonality and Gram–Schmidt, bilinear and sesquilinear forms, quadratic forms and principal axis transformation.",
        },
    },
    # --- stochastik ----------------------------------------------------------
    {
        "id": "beschreibende-statistik-und-daten",
        "oberklasse": "stochastik",
        "label": {"de": "Beschreibende Statistik und Daten", "en": "Descriptive statistics and data"},
        "beschreibung": {
            "de": "Daten erheben, ordnen und darstellen: Häufigkeiten, Diagramme, Mittelwert, Median, Spannweite und Streuungsmaße.",
            "en": "Collecting, ordering and displaying data: frequencies, charts, mean, median, range and measures of spread.",
        },
    },
    {
        "id": "wahrscheinlichkeitsrechnung",
        "oberklasse": "stochastik",
        "label": {"de": "Wahrscheinlichkeitsrechnung", "en": "Probability"},
        "beschreibung": {
            "de": "Zufallsexperimente und Ereignisse, Laplace-Wahrscheinlichkeit, mehrstufige Experimente, Baumdiagramm, bedingte Wahrscheinlichkeit und Unabhängigkeit.",
            "en": "Random experiments and events, Laplace probability, multi-stage experiments, tree diagrams, conditional probability and independence.",
        },
    },
    {
        "id": "zufallsgroessen-und-verteilungen",
        "oberklasse": "stochastik",
        "label": {"de": "Zufallsgrößen und Verteilungen", "en": "Random variables and distributions"},
        "beschreibung": {
            "de": "Zufallsgrößen mit Erwartungswert und Varianz, Binomial-, Poisson- und Normalverteilung, Bernoulli-Ketten, diskrete und stetige Verteilungen.",
            "en": "Random variables with expectation and variance, binomial, Poisson and normal distributions, Bernoulli trials, discrete and continuous distributions.",
        },
    },
    {
        "id": "beurteilende-statistik",
        "oberklasse": "stochastik",
        "label": {"de": "Beurteilende Statistik", "en": "Inferential statistics"},
        "beschreibung": {
            "de": "Von der Stichprobe auf die Gesamtheit schließen: Schätzen, Konfidenzintervall, Hypothesentest, Signifikanz und die Wahl eines zulässigen Verfahrens.",
            "en": "Inferring from a sample to the population: estimation, confidence intervals, hypothesis tests, significance, and choosing a valid procedure.",
        },
    },
    {
        "id": "stochastische-prozesse-und-simulation",
        "oberklasse": "stochastik",
        "label": {"de": "Stochastische Prozesse und Simulation", "en": "Stochastic processes and simulation"},
        "beschreibung": {
            "de": "Zufall über die Zeit und am Rechner: Irrfahrten, Markovketten, Pseudozufallszahlen, Monte-Carlo-Verfahren und stochastische Modelle.",
            "en": "Randomness over time and on the computer: random walks, Markov chains, pseudorandom numbers, Monte Carlo methods and stochastic models.",
        },
    },
    # --- grundlagen-und-strukturen -------------------------------------------
    {
        "id": "logik-und-beweise",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Logik und Beweise", "en": "Logic and proof"},
        "beschreibung": {
            "de": "Aussagen, Junktoren und Quantoren, Boolesche Algebra, Beweisverfahren wie direkter und indirekter Beweis und vollständige Induktion.",
            "en": "Statements, connectives and quantifiers, Boolean algebra, and proof techniques such as direct proof, proof by contradiction and induction.",
        },
    },
    {
        "id": "mengenlehre",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Mengenlehre", "en": "Set theory"},
        "beschreibung": {
            "de": "Mengen und ihre Schreibweise, Teilmenge, Vereinigung, Schnitt, Differenz, Komplement und Abbildungen zwischen Mengen.",
            "en": "Sets and their notation, subset, union, intersection, difference, complement, and mappings between sets.",
        },
    },
    {
        "id": "zahlentheorie",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Zahlentheorie", "en": "Number theory"},
        "beschreibung": {
            "de": "Teilbarkeit, Primzahlen, ggT und kgV, Kongruenzen und Restklassen sowie ihre Anwendung in der Kryptologie.",
            "en": "Divisibility, primes, gcd and lcm, congruences and residue classes, and their use in cryptology.",
        },
    },
    {
        "id": "algebraische-strukturen",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Algebraische Strukturen", "en": "Algebraic structures"},
        "beschreibung": {
            "de": "Gruppen, Ringe und Körper, Untergruppen und Homomorphismen, Gruppenwirkungen und Symmetriegruppen.",
            "en": "Groups, rings and fields, subgroups and homomorphisms, group actions and symmetry groups.",
        },
    },
    {
        "id": "kombinatorik",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Kombinatorik", "en": "Combinatorics"},
        "beschreibung": {
            "de": "Zählen ohne Aufzählen: Permutationen, Variationen, Kombinationen, Binomialkoeffizient und die Zählprinzipien dahinter.",
            "en": "Counting without listing: permutations, arrangements, combinations, the binomial coefficient and the counting principles behind them.",
        },
    },
    {
        "id": "graphen-und-diskrete-strukturen",
        "oberklasse": "grundlagen-und-strukturen",
        "label": {"de": "Graphen und diskrete Strukturen", "en": "Graphs and discrete structures"},
        "beschreibung": {
            "de": "Graphen und ihre Algorithmen — kürzeste Wege, Flüsse, Matchings — sowie Rekursion und andere diskrete Methoden.",
            "en": "Graphs and their algorithms — shortest paths, flows, matchings — together with recursion and other discrete methods.",
        },
    },
    # --- numerik-und-optimierung ---------------------------------------------
    {
        "id": "numerische-verfahren",
        "oberklasse": "numerik-und-optimierung",
        "label": {"de": "Numerische Verfahren", "en": "Numerical methods"},
        "beschreibung": {
            "de": "Näherungsweise rechnen: Iteration und Newton-Verfahren, Interpolation, numerische Integration und die Numerik linearer Systeme und Differentialgleichungen.",
            "en": "Computing approximately: iteration and Newton's method, interpolation, numerical integration, and the numerics of linear systems and differential equations.",
        },
    },
    {
        "id": "fehler-und-genauigkeit",
        "oberklasse": "numerik-und-optimierung",
        "label": {"de": "Fehler und Genauigkeit", "en": "Error and accuracy"},
        "beschreibung": {
            "de": "Wie genau ein gerechnetes Ergebnis ist: Gleitkommadarstellung, Rundungsfehler, Kondition und Stabilität, Fehlerfortpflanzung und Ausgleichsrechnung.",
            "en": "How accurate a computed result is: floating point representation, rounding error, conditioning and stability, error propagation and least squares.",
        },
    },
    {
        "id": "optimierung",
        "oberklasse": "numerik-und-optimierung",
        "label": {"de": "Optimierung", "en": "Optimisation"},
        "beschreibung": {
            "de": "Das Beste unter Nebenbedingungen suchen: lineare und nichtlineare Optimierung und kombinatorische Optimierungsprobleme.",
            "en": "Searching for the best solution under constraints: linear and nonlinear programming and combinatorial optimisation problems.",
        },
    },
    {
        "id": "algorithmen-und-rechnereinsatz",
        "oberklasse": "numerik-und-optimierung",
        "label": {"de": "Algorithmen und Rechnereinsatz", "en": "Algorithms and computing"},
        "beschreibung": {
            "de": "Mathematik als Verfahrensvorschrift: elementare Algorithmen, ihre Umsetzung am Rechner und computerorientierte Mathematik.",
            "en": "Mathematics as a procedure: elementary algorithms, their implementation on a computer, and computer-oriented mathematics.",
        },
    },
    # --- angewandte-mathematik -----------------------------------------------
    {
        "id": "finanzmathematik",
        "oberklasse": "angewandte-mathematik",
        "label": {"de": "Finanzmathematik", "en": "Financial mathematics"},
        "beschreibung": {
            "de": "Zinseszins, Renten, Tilgung und Abschreibung — das Rechnen mit Geld über die Zeit.",
            "en": "Compound interest, annuities, amortisation and depreciation — calculating with money over time.",
        },
    },
    {
        "id": "mechanik-und-bewegung",
        "oberklasse": "angewandte-mathematik",
        "label": {"de": "Mechanik und Bewegung", "en": "Mechanics and motion"},
        "beschreibung": {
            "de": "Der Mechanikteil der Mathematiklehrpläne: Kinematik, Kräfte und Gleichgewicht, Newtons Gesetze, Impuls, Arbeit und Energie.",
            "en": "The mechanics part of mathematics syllabuses: kinematics, forces and equilibrium, Newton's laws, momentum, work and energy.",
        },
    },
]


# What happens to each of the 34 classes in ../klassen.json if this draft is
# adopted (order 42 §5).  Exactly one decision per old class, from the closed
# set below; `alt-neu.md` is the readable form of this table and `pruefe.py`
# checks both against klassen.json.
#
#   bleibt        id and scope survive unchanged
#   umbenannt     one successor under a different id
#   aufgeteilt    several successors
#   verschmolzen  one successor that another old class also feeds
#   entfaellt     no successor on the topic axis
ENTSCHEIDUNGEN = ("bleibt", "umbenannt", "aufgeteilt", "verschmolzen", "entfaellt")

ALT_NEU = [
    {
        "id": "grundrechenarten",
        "entscheidung": "umbenannt",
        "ziel": ["zahlen-und-rechenoperationen"],
        "begruendung": "Keine Quellzeile nennt die vier Grundrechenarten getrennt von den Zahlen, mit denen gerechnet wird; die Lernbereiche heissen 'Zahlen und Operationen'. Die Nachfolgerin traegt beides.",
    },
    {
        "id": "bruchrechnung",
        "entscheidung": "umbenannt",
        "ziel": ["bruch-und-dezimalzahlen"],
        "begruendung": "Die Quellen fuehren Brueche und Dezimalzahlen als einen Gegenstand ('Brueche, Dezimalzahlen und Prozentsaetze', 'Rationale Zahlen'); der alte Name nennt nur die Haelfte.",
    },
    {
        "id": "potenzen-und-wurzeln",
        "entscheidung": "bleibt",
        "ziel": ["potenzen-und-wurzeln"],
        "begruendung": "36 Quellzeilen tragen genau diesen Gegenstand, unter genau diesem Namen.",
    },
    {
        "id": "prozent-und-einheiten",
        "entscheidung": "aufgeteilt",
        "ziel": ["prozent-und-zinsrechnung", "groessen-und-einheiten"],
        "begruendung": "In keiner einzigen Quelle stehen Prozent und Einheiten zusammen. Sie sind zwei starke, getrennte Lernbereiche, und die Zusammenlegung war der Grund, warum diese Klasse mit sechs Symbolen zu den duennsten gehoerte.",
    },
    {
        "id": "zahlenmengen",
        "entscheidung": "verschmolzen",
        "ziel": ["zahlen-und-rechenoperationen"],
        "begruendung": "Zahlbereiche kommen in den Quellen nicht als eigener Lernbereich vor, sondern als Reichweite des Rechnens ('Natuerliche Zahlen', 'Ganze Zahlen', 'Das reelle Zahlensystem').",
    },
    {
        "id": "vergleiche-und-relationen",
        "entscheidung": "entfaellt",
        "ziel": [],
        "begruendung": "Keine der 1397 Zeilen benennt Vergleichszeichen als Thema. Gleich, kleiner und groesser kommen in jedem Gebiet vor; das ist eine Eigenschaft von Zeichen, nicht von Aufgaben, und gehoert auf die Notationsachse.",
    },
    {
        "id": "algebra-und-gleichungen",
        "entscheidung": "aufgeteilt",
        "ziel": ["terme-und-umformungen", "gleichungen-und-ungleichungen"],
        "begruendung": "Die Quellen trennen beides durchgaengig ('Terme und Gleichungen', 'M7 1 Terme mit Variablen' gegen 'M8 6 Lineare Gleichungssysteme'), und eine Aufgabe laesst sich eindeutig trennen: steht ein Gleichheitszeichen mit gesuchter Loesungsmenge da oder nicht.",
    },
    {
        "id": "funktionen",
        "entscheidung": "aufgeteilt",
        "ziel": [
            "funktionsbegriff-und-darstellung",
            "lineare-und-quadratische-funktionen",
            "polynom-und-rationale-funktionen",
        ],
        "begruendung": "144 A-Zeilen stehen hinter den Funktionen; die Lehrplaene fuehren die Funktionsfamilien einzeln und in fester Reihenfolge. Eine Klasse waere hier das groesste Sammelbecken des Bestands.",
    },
    {
        "id": "exponential-und-logarithmus",
        "entscheidung": "umbenannt",
        "ziel": ["exponential-und-logarithmusfunktionen"],
        "begruendung": "Gleicher Gegenstand, aber die Quellen nennen durchweg die Funktionen, nicht die Rechenoperation.",
    },
    {
        "id": "trigonometrie",
        "entscheidung": "aufgeteilt",
        "ziel": ["trigonometrie-und-dreiecksberechnung", "trigonometrische-funktionen"],
        "begruendung": "Die Quellen fuehren beides getrennt und teils in verschiedenen Jahrgangsstufen ('Trigonometrie' unter Geometrie, 'Trigonometrische Funktionen' unter Functions). Die Trennfrage ist scharf: steht ein Dreieck in der Aufgabe oder ein Funktionsgraph.",
    },
    {
        "id": "grenzwerte",
        "entscheidung": "verschmolzen",
        "ziel": ["folgen-reihen-und-grenzwerte"],
        "begruendung": "Keine Quellzeile nennt Grenzwerte ohne Folgen oder Reihen; in Index B heisst der Gegenstand durchgaengig 'Konvergenz, Grenzwerte und Reihen'.",
    },
    {
        "id": "differentialrechnung",
        "entscheidung": "bleibt",
        "ziel": ["differentialrechnung"],
        "begruendung": "54 Zeilen aus allen drei Indizes, unter genau diesem Namen.",
    },
    {
        "id": "integralrechnung",
        "entscheidung": "bleibt",
        "ziel": ["integralrechnung"],
        "begruendung": "22 Zeilen aus allen drei Indizes, unter genau diesem Namen.",
    },
    {
        "id": "folgen-und-reihen",
        "entscheidung": "umbenannt",
        "ziel": ["folgen-reihen-und-grenzwerte"],
        "begruendung": "Gleicher Gegenstand, erweitert um die Grenzwerte, die in den Quellen nie allein stehen.",
    },
    {
        "id": "mengenlehre",
        "entscheidung": "bleibt",
        "ziel": ["mengenlehre"],
        "begruendung": "Bleibt als Gegenstand, aber die Evidenz ist duenn: drei Quellzeilen tragen 31 Symbole. Das ist der staerkste Einzelbefund gegen den heutigen Bestand.",
    },
    {
        "id": "logik",
        "entscheidung": "umbenannt",
        "ziel": ["logik-und-beweise"],
        "begruendung": "Der Anzeigetext hiess schon 'Logik und Beweise'; die id zieht nach, und die Quellen nennen Beweisverfahren ausdruecklich.",
    },
    {
        "id": "vektorrechnung",
        "entscheidung": "aufgeteilt",
        "ziel": ["vektoren-und-geometrie-im-raum", "vektorraeume-und-lineare-abbildungen"],
        "begruendung": "In der Schule ist der Vektor ein Pfeil im Anschauungsraum (36 A-Zeilen, Geraden und Ebenen), in der Universitaet ein Element eines Vektorraums (10 B-Zeilen, Basis und Dimension). Es sind zwei Gegenstaende mit verschiedenen Aufgaben.",
    },
    {
        "id": "matrizen-und-determinanten",
        "entscheidung": "bleibt",
        "ziel": ["matrizen-und-determinanten"],
        "begruendung": "12 Zeilen aus allen drei Indizes, unter genau diesem Namen.",
    },
    {
        "id": "geometrie",
        "entscheidung": "aufgeteilt",
        "ziel": [
            "figuren-koerper-und-lagebeziehungen",
            "umfang-flaeche-und-volumen",
            "kongruenz-aehnlichkeit-und-abbildungen",
            "koordinatengeometrie",
        ],
        "begruendung": "326 Zeilen, ein Viertel der gesamten Evidenz, haengen an der Geometrie. Eine einzige Klasse dafuer reisst die 15-Prozent-Grenze und traegt Aufgaben, die nichts miteinander zu tun haben.",
    },
    {
        "id": "stochastik",
        "entscheidung": "aufgeteilt",
        "ziel": [
            "beschreibende-statistik-und-daten",
            "wahrscheinlichkeitsrechnung",
            "zufallsgroessen-und-verteilungen",
            "beurteilende-statistik",
            "stochastische-prozesse-und-simulation",
        ],
        "begruendung": "196 Zeilen, und die Lehrplaene fuehren Daten, Zufall, Verteilungen und Tests als getrennte Lernbereiche mit eigener Notation.",
    },
    {
        "id": "kombinatorik",
        "entscheidung": "bleibt",
        "ziel": ["kombinatorik"],
        "begruendung": "Neun Quellzeilen tragen genau diesen Gegenstand.",
    },
    {
        "id": "zahlentheorie",
        "entscheidung": "bleibt",
        "ziel": ["zahlentheorie"],
        "begruendung": "Bleibt, ist aber mit einer einzigen Quellzeile die schwaechste Klasse des Entwurfs und traegt deshalb schwach_belegt.",
    },
    {
        "id": "komplexe-zahlen",
        "entscheidung": "bleibt",
        "ziel": ["komplexe-zahlen"],
        "begruendung": "Sieben Zeilen aus allen drei Indizes. Die Funktionentheorie ist davon getrennt, weil die Quellen sie trennen.",
    },
    {
        "id": "vektoranalysis",
        "entscheidung": "bleibt",
        "ziel": ["vektoranalysis"],
        "begruendung": "Fuenf Zeilen aus allen drei Indizes, unter genau diesem Namen.",
    },
    {
        "id": "abstrakte-algebra",
        "entscheidung": "umbenannt",
        "ziel": ["algebraische-strukturen"],
        "begruendung": "Die Quellen nennen den Gegenstand bei seinen Objekten ('Gruppen, Ringe und Koerper', 'Algebraische Strukturen'), nie 'abstrakte Algebra'.",
    },
    {
        "id": "topologie-und-analysis",
        "entscheidung": "umbenannt",
        "ziel": ["analytische-grundlagen-und-raeume"],
        "begruendung": "Was die Quellen tragen, sind Axiome, Vollstaendigkeit, metrische und normierte Raeume. Topologie als eigener Gegenstand kommt in keiner der 1397 Zeilen vor; der Name versprach mehr als die Evidenz hergibt.",
    },
    {
        "id": "numerik",
        "entscheidung": "aufgeteilt",
        "ziel": [
            "numerische-verfahren",
            "fehler-und-genauigkeit",
            "algorithmen-und-rechnereinsatz",
        ],
        "begruendung": "Index B und C fuehren Verfahren, Fehlerrechnung und Rechnereinsatz als getrennte Module; die Optimierung kommt als eigene Klasse hinzu, weil Kreyszig sie als eigenes Kapitel fuehrt.",
    },
    {
        "id": "griechische-buchstaben",
        "entscheidung": "entfaellt",
        "ziel": [],
        "begruendung": "Benennt kein Thema. Ein griechischer Buchstabe kommt in der Trigonometrie, in der Stochastik und in der Mechanik vor; auf der Themenachse behauptet er ein Gebiet, das er nicht hat. Gehoert auf die Notationsachse.",
    },
    {
        "id": "notation-und-struktur",
        "entscheidung": "entfaellt",
        "ziel": [],
        "begruendung": "Dasselbe, und mit 51 Eintraegen der groesste Posten des heutigen Bestands. Klammern und Indizes sind Schreibweise, kein Gegenstand. Gehoert auf die Notationsachse.",
    },
    {
        "id": "stufe-unterstufe",
        "entscheidung": "bleibt",
        "ziel": [],
        "begruendung": "Liegt auf der Stufenachse. Dieser Entwurf ist stufenfrei und entscheidet S-2 nicht; er liefert nur die Stufenwerte je Klasse.",
    },
    {
        "id": "stufe-mittelstufe",
        "entscheidung": "bleibt",
        "ziel": [],
        "begruendung": "Liegt auf der Stufenachse, siehe stufe-unterstufe.",
    },
    {
        "id": "stufe-oberstufe",
        "entscheidung": "bleibt",
        "ziel": [],
        "begruendung": "Liegt auf der Stufenachse, siehe stufe-unterstufe.",
    },
    {
        "id": "stufe-grundstudium",
        "entscheidung": "bleibt",
        "ziel": [],
        "begruendung": "Liegt auf der Stufenachse, siehe stufe-unterstufe.",
    },
    {
        "id": "stufe-hoehere-mathematik",
        "entscheidung": "bleibt",
        "ziel": [],
        "begruendung": "Liegt auf der Stufenachse, siehe stufe-unterstufe.",
    },
]
