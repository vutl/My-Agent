import pytest

from app.agents.research_report_math import admit, scan, typst_string


@pytest.mark.parametrize("value,originals,kinds", [
    (r"cost \$5; $a < b$ and $c > d$", ["$a < b$", "$c > d$"], ["inline", "inline"]),
    ("$a$$b$", ["$a$", "$b$"], ["inline", "inline"]),
    ("$$a\n< b$$ $c$", ["$$a\n< b$$", "$c$"], ["display", "inline"]),
    ("before $unclosed", ["$unclosed"], ["inline"]),
    ("$$a$$$b$", ["$$a$$", "$b$"], ["display", "inline"]),
])
def test_lossless_scanner_offsets(value, originals, kinds):
    spans = scan(value)
    assert [span.original for span in spans] == originals
    assert [span.kind for span in spans] == kinds
    assert all(value[span.start:span.end] == span.original for span in spans)
    assert spans[-1].balanced == (value != "before $unclosed")


@pytest.mark.parametrize("body", [r"a < b", r"c > d", r"\frac{x_1}{\sqrt{y}}", r"\sum_{i=1}^n x_i",
                                      r"a<b \land c>d", r"a<b\land c>d", r"a<b<c", r"a<b<=c>d",
                                      r"a<b+c>d", r"a<b\leq c>d", r"a<b \lor c>d",
                                      r"a<b-c>d", r"a<b>c", r"a <b > c", r"(a)<b>\frac{c}{d}",
                                      r"x<lower-upper>y", r"a<b>c<d>e",
                                      r"\begin{pmatrix}a & b \\ c & d\end{pmatrix}", r"|x| \leq 2"])
def test_mathematical_allowlist(body):
    assert admit(body)


@pytest.mark.parametrize("body", [r'\newcommand{\x}{a}', r'\iftypst #read("x")\fi', r'\input{secret}',
    r'\include{secret}', r'\label{x}', r'\cite{x}', r'\textcolor{red}{x}', r'\href{https://evil}{x}',
    r'\begin{document}x\end{document}', r'\begin{matrix}x\end{cases}', '<b>x</b>', '#import "x"',
    '@x', '`#read`', 'x % comment', 'x\x00', r'\unknown{x}', r'\frac{x}{', r'\begin{matrix}x', r'\$x',
    '<img src=x>', '<input disabled>', '<b title="x">y</b>', '<!-- comment -->', '<?control?>',
    'a<b>', '<b>c', 'a<b/>c', 'a<b title="x">c', 'a<b disabled>c', 'a</b>c',
    'a<!-- comment -->c', 'a<?control?>c', 'a<b>c</b>d', r'a<b>c \input{x}',
    r'a<b-c>d #read("x")',
    r'a<b \land c>d #read("x")', r'a<b \land c>d \input{x}'])
def test_controls_are_never_admitted(body):
    assert not admit(body)


def test_typst_string_uses_quoted_values_and_escapes_controls():
    assert typst_string('`"\\\n\t\x00') == '"`\\"\\\\\\u{a}\\u{9}\\u{0}"'


@pytest.mark.parametrize("formula", [
    r"r_t = \alpha \, \mathrm{SR}_t - \beta P_t",
    r"h_k \sim \mathcal{CN}(0, \beta_0 d_k^{-2})",
    r"\Pr[\tau_k > \tau_{\max}] \le \epsilon",
    r"\max_{\mathbf{q}} \sum_{k=1}^{K} \log_2\left(1 + \frac{p_k |h_k|^2}{\sigma^2}\right)",
    r"\mathbb{E}\left[\sum_t \gamma^t r_t\right] \text{ s.t. } \lVert \mathbf{q} \rVert \le 1",
    r"\operatorname{argmax}_a Q(s, a) = \langle \boldsymbol{w}, \phi(s) \rangle",
])
def test_common_paper_notation_is_admitted(formula):
    # Papers write fonts, operators and delimiters constantly; rejecting them turned every formula into raw LaTeX.
    assert admit(formula)


@pytest.mark.parametrize("formula", [r"\text{#read(x)}", r"\input{x}", r'\text{"x"}', r"\def\x{y}"])
def test_text_cannot_carry_typst_code_or_unknown_commands(formula):
    assert not admit(formula)
