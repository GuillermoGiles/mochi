from backend.app.fragmentar import MAXIMO, Parte, fragmentar, huella, normalizar, sin_texto

ORACION = "La normalización evita la redundancia en las tablas de una base de datos. "


def pagina(n: int, texto: str) -> Parte:
    return Parte(normalizar(texto), n)


def test_normalizar():
    assert normalizar("clasi-\nficación de ﬁguras") == "clasificación de figuras"
    assert normalizar("a\x00b\r\n\r\n\r\n\r\nc \t d") == "ab\n\nc d"
    assert normalizar("x² + y²") == "x² + y²"
    # Un guion con sentido no se pega: UTN-\nFRLP, 2020-\n2021.
    assert normalizar("UTN-\nFRLP") == "UTN-\nFRLP"


def test_largo_y_solapamiento():
    texto = "".join(f"Oración número {i} sobre transacciones y bloqueos. " for i in range(200))
    fs = fragmentar([Parte(texto.strip())])
    assert len(fs) > 5 and all(len(f.texto) <= MAXIMO for f in fs)
    for a, b in zip(fs, fs[1:]):
        assert b.texto.split(". ")[0] in a.texto  # empieza repitiendo el final del anterior
    todo = " ".join(f.texto for f in fs)
    assert all(f"número {i} " in todo for i in range(200))
    assert fs[0].pagina_desde is None and fs[0].seccion is None


def test_texto_sin_puntos_ni_espacios():
    for texto in ("palabra " * 1000, "x" * 5000):
        fs = fragmentar([Parte(texto.strip())])
        assert all(len(f.texto) <= MAXIMO for f in fs)
        assert sum(len(f.texto) for f in fs) >= len(texto.strip()) * 0.99


def test_paginas_largas_no_se_mezclan():
    fs = fragmentar([pagina(1, ORACION * 10), pagina(2, ORACION * 10)])
    assert [(f.pagina_desde, f.pagina_hasta) for f in fs] == [(1, 1), (2, 2)]


def test_diapositivas_cortas_se_juntan_con_su_rango():
    fs = fragmentar([pagina(i, f"Diapositiva {i}: " + ORACION) for i in range(1, 9)])
    assert fs[0].pagina_desde == 1 and fs[-1].pagina_hasta == 8
    assert all(1 <= f.pagina_hasta - f.pagina_desde + 1 <= 6 for f in fs)


def test_oracion_cortada_entre_paginas():
    fs = fragmentar([pagina(1, ORACION * 8 + "Una clave foránea es"), pagina(2, "la que apunta a otra tabla. " + ORACION * 8)])
    assert "clave foránea es\nla que apunta" in fs[1].texto and (fs[1].pagina_desde, fs[1].pagina_hasta) == (1, 2)


def test_las_secciones_no_se_mezclan():
    fs = fragmentar([Parte("Texto corto uno.", seccion="Introducción"), Parte("Texto corto dos.", seccion="Índices")])
    assert [(f.seccion, f.texto) for f in fs] == [("Introducción", "Texto corto uno."), ("Índices", "Texto corto dos.")]


def test_escaneados():
    assert sin_texto([]) and sin_texto([pagina(1, ""), pagina(2, " ")])
    assert sin_texto([pagina(i, "Escaneado con CamScanner") for i in range(1, 9)])
    assert not sin_texto([pagina(1, ORACION)])


def test_huella():
    a = [pagina(1, "hola")]
    assert huella(a, "m/1") == huella([pagina(1, "hola")], "m/1")
    assert len({huella(a, "m/1"), huella(a, "m/2"), huella([pagina(2, "hola")], "m/1"), huella([pagina(1, "chau")], "m/1")}) == 4
