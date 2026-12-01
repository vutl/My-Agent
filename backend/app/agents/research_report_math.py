"""Lossless dollar scanning and a deliberately small, evidence-neutral math policy.

MiTeX evaluates converted Typst. Only admitted mathematical syntax reaches it;
everything else remains literal text. Admission never establishes source support.
"""
from dataclasses import dataclass
import re
import unicodedata


POLICY = "research-math-v3-mitex-0.2.6"
COMMANDS = frozenset("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda
mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega
Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
frac dfrac tfrac sqrt binom sum prod coprod int iint iiint oint lim min max inf sup
sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln exp det gcd
le leq ge geq ne neq approx sim simeq equiv cong propto ll gg in notin ni subset
subseteq supset supseteq cup cap setminus emptyset varnothing forall exists neg
land lor wedge vee implies iff to mapsto rightarrow leftarrow leftrightarrow
Rightarrow Leftarrow Leftrightarrow infty partial nabla ell hbar Re Im
cdot times div pm mp circ bullet star ast oplus otimes perp parallel mid
ldots cdots vdots ddots dots left right big Big bigg Bigg
hat widehat bar overline vec dot ddot tilde widetilde underbrace overbrace
begin end
mathrm mathbf mathit mathsf mathtt mathcal mathbb mathfrak mathscr boldsymbol bm text textrm textbf textit
mbox operatorname Pr arg argmax argmin mathop limits nolimits displaystyle textstyle
langle rangle lvert rvert lVert rVert Vert vert lfloor rfloor lceil rceil
quad qquad top dagger prime odot otimes oslash triangleq coloneqq leqslant geqslant prec succ preceq succeq
bigcup bigcap bigoplus bigotimes sqcup sqcap aleph check breve acute grave underline overrightarrow
overset underset stackrel xrightarrow uparrow downarrow updownarrow longrightarrow longleftarrow
varPhi varPsi varOmega varGamma varDelta varTheta varLambda varPi varSigma varUpsilon varXi
""".split())
ENVIRONMENTS = frozenset("matrix pmatrix bmatrix vmatrix Vmatrix cases aligned gathered split".split())
COMMAND = re.compile(r"\\([A-Za-z]+|[^A-Za-z])")
# Attributes must have HTML syntax. In particular, a comparison such as
# a<b \land c>d contains a LaTeX command, not an attribute on a b element.
HTML = re.compile(r"""<(?:/?[A-Za-z][A-Za-z0-9:-]*(?:\s+[A-Za-z_:][A-Za-z0-9_.:-]*(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?)*\s*/?|![^<>]*|\?[^<>]*)>""")


def math_has_html(body):
    """Disambiguate bare angle pairs by their mathematical operand context.

    Inside a formula, a<b>c and a<b-c>d are comparison chains. Only a bare
    name/subtraction between operands gets this interpretation; standalone tags,
    attributes, closing/self-closing tags and HTML controls remain forbidden.
    The rest of admission still checks every character and LaTeX command.
    """
    for match in HTML.finditer(body):
        left, right = body[:match.start()].rstrip(), body[match.end():].lstrip()
        if (not re.fullmatch(r"<[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\s*>", match[0])
                or not left or not right
                or not (left[-1].isalnum() or left[-1] in ")]}|!'")
                or not (right[0].isalnum() or right[0] in "([{|\\")):
            return True
    return False


@dataclass(frozen=True)
class MathSpan:
    start: int
    end: int
    delimiter: str
    body: str
    balanced: bool

    @property
    def kind(self):
        return "display" if self.delimiter == "$$" else "inline"

    @property
    def original(self):
        return self.delimiter + self.body + (self.delimiter if self.balanced else "")

    @property
    def admitted(self):
        return self.balanced and admit(self.body)


def scan(value):
    """Return spans with original offsets, including unmatched trailing input.

    A dollar preceded by an odd number of backslashes is literal. Within an
    inline span the first unescaped dollar closes it, allowing $a$$b$ adjacency.
    """
    def escaped(index):
        previous = index - 1
        while previous >= 0 and value[previous] == "\\":
            previous -= 1
        return (index - previous - 1) % 2 == 1

    spans, index = [], 0
    while index < len(value):
        if value[index] != "$" or escaped(index):
            index += 1
            continue
        start = index
        delimiter = "$$" if value.startswith("$$", index) else "$"
        index += len(delimiter)
        body_start = index
        while index < len(value):
            if value.startswith(delimiter, index) and not escaped(index):
                break
            index += 1
        balanced = index < len(value)
        body = value[body_start:index]
        if balanced:
            index += len(delimiter)
        spans.append(MathSpan(start, index, delimiter, body, balanced))
    return spans


def admit(body):
    if not body.strip() or len(body) > 10000 or math_has_html(body):
        return False
    environments = []
    def environment(match):
        command, name = match.groups()
        if name not in ENVIRONMENTS:
            raise ValueError
        if command == "begin":
            environments.append(name)
        elif not environments or environments.pop() != name:
            raise ValueError
        return ""
    try:
        text = re.sub(r"\\(begin|end)\{([A-Za-z]+)\}", environment, body)
    except ValueError:
        return False
    if environments:
        return False
    for match in COMMAND.finditer(text):
        if match[1] not in COMMANDS and match[1] not in {"\\", "{", "}", "|", ",", ";", "!", ":", " ", "%", "_"}:
            return False
        if match[1] in {"begin", "end"}:
            return False
    text = COMMAND.sub("", text)
    braces = 0
    for char in text:
        if char == "{":
            braces += 1
        elif char == "}":
            braces -= 1
            if braces < 0:
                return False
        if (not char.isalnum() and char not in " +-=*/^_{}()[]|&.,:;!?'< >\t\n"
                and unicodedata.category(char) not in {"Sm", "Mn"}):
            return False
    return braces == 0


def prose_parts(value):
    """Return ordinary prose without connecting it across admitted spans."""
    parts, previous = [], 0
    for span in scan(value):
        if span.admitted:
            parts.append(value[previous:span.start])
            previous = span.end
    parts.append(value[previous:])
    return parts


def typst_string(value):
    """Serialize data as a Typst string, never as raw/code fences."""
    parts = []
    for char in str(value):
        if char in {"\\", '"'}:
            parts.append("\\" + char)
        elif unicodedata.category(char) == "Cc":
            parts.append("\\u{" + format(ord(char), "x") + "}")
        else:
            parts.append(char)
    return '"' + "".join(parts) + '"'
