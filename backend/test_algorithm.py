"""Verificación del motor de sorteo. No requiere dependencias extra.

Ejecutar:
    python test_algorithm.py
"""

from types import SimpleNamespace

from main import Participant, build_message, find_hamiltonian_cycle


def rule(giver: str, receiver: str):
    return SimpleNamespace(giver=giver, receiver=receiver)


def assert_single_cycle(order, names):
    assert sorted(order) == list(range(len(names))), "El ciclo debe incluir a TODOS"


def test_simple_cycle():
    names = ["A", "B", "C", "D"]
    order = find_hamiltonian_cycle(names, [], [], seed=1)
    assert_single_cycle(order, names)
    # Es un ciclo: nunca se regala a sí mismo.
    for pos, giver in enumerate(order):
        assert order[(pos + 1) % len(order)] != giver


def test_blacklist_respected():
    names = ["A", "B", "C"]
    # A no puede regalarle a B.
    order = find_hamiltonian_cycle(names, [rule("A", "B")], [], seed=2)
    edges = {(order[p], order[(p + 1) % len(order)]) for p in range(len(order))}
    assert (0, 1) not in edges, "La blacklist debe respetarse"


def test_whitelist_forced():
    names = ["A", "B", "C", "D"]
    # A -> C obligatorio.
    order = find_hamiltonian_cycle(names, [], [rule("A", "C")], seed=3)
    edges = {(order[p], order[(p + 1) % len(order)]) for p in range(len(order))}
    assert (0, 2) in edges, "La whitelist debe forzarse"


def test_impossible_raises():
    names = ["A", "B", "C"]
    # A no puede regalar a nadie => imposible.
    blacklist = [rule("A", "B"), rule("A", "C")]
    try:
        find_hamiltonian_cycle(names, blacklist, [], seed=4)
    except ValueError:
        return
    raise AssertionError("Debía fallar con una blacklist imposible")


def test_contradiction_raises():
    names = ["A", "B", "C"]
    try:
        find_hamiltonian_cycle(names, [rule("A", "B")], [rule("A", "B")], seed=5)
    except ValueError:
        return
    raise AssertionError("Debía detectar whitelist + blacklist contradictorias")


def test_message_personalization():
    juan = Participant(
        name="Juan",
        email="juan@example.com",
        intro="Epale Juancho, adivina que, te toco...",
    )
    pedro = Participant(name="Pedro", email="pedro@example.com", descriptor="el sensacional Pedrito")
    pablo = Participant(name="Pablo", email="pablo@example.com", descriptor="el espectacular Pablo")
    assert build_message(juan, pedro) == (
        "Epale Juancho, adivina que, te toco... el sensacional Pedrito"
    )
    assert build_message(juan, pablo) == (
        "Epale Juancho, adivina que, te toco... el espectacular Pablo"
    )


def test_message_defaults():
    ana = Participant(name="Ana", email="ana@example.com")
    beto = Participant(name="Beto", email="beto@example.com")
    message = build_message(ana, beto)
    assert "Ana" in message and "Beto" in message


if __name__ == "__main__":
    test_simple_cycle()
    test_blacklist_respected()
    test_whitelist_forced()
    test_impossible_raises()
    test_contradiction_raises()
    test_message_personalization()
    test_message_defaults()
    print("OK - todos los tests del motor de sorteo pasaron (7/7)")
