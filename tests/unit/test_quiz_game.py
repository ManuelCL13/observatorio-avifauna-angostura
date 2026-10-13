import random
from collections.abc import Callable, Sequence

from observatorio.core.quiz_game import QuizGame
from observatorio.data.schemas import QuizChoice, QuizItem


def item(key: str, correct: int = 0, options: int = 4, lang: str = "es") -> QuizItem:
    return QuizItem(
        key=key,
        text=f"{key}-{lang}",
        explanation="",
        choices=[QuizChoice(f"{key}-{lang}-{i}", i == correct) for i in range(options)],
    )


def loader(lang: str = "es") -> Callable[[Sequence[str]], list[QuizItem]]:
    def load(keys: Sequence[str]) -> list[QuizItem]:
        return [item(key, lang=lang) for key in keys]

    return load


def new_game(count: int = 3, pool: int = 6, seed: int = 1) -> QuizGame:
    keys = [f"q{i}" for i in range(pool)]
    return QuizGame.new(keys, count, loader(), random.Random(seed))


def correct_index(game: QuizGame, it: QuizItem) -> int:
    return next(i for i, c in enumerate(game.displayed_choices(it)) if c.correct)


def test_picks_distinct_random_questions() -> None:
    game = new_game(count=3, pool=6)

    assert game.total == 3
    assert len(set(game.keys)) == 3
    assert not game.finished


def test_never_asks_more_questions_than_available() -> None:
    assert new_game(count=10, pool=2).total == 2


def test_choices_are_shuffled_but_stable() -> None:
    game = new_game(count=6, pool=6, seed=7)
    positions = []
    while not game.finished:
        it = item(game.keys[game.current])
        first = [c.text for c in game.displayed_choices(it)]
        assert [c.text for c in game.displayed_choices(it)] == first  # same order on re-render
        positions.append(correct_index(game, it))
        game.answer(it, 0)
        game.next()
    assert len(set(positions)) > 1  # the right answer is not always in the same place


def test_score_counts_first_answers_only() -> None:
    game = new_game(count=2)
    first = item(game.keys[0])
    right = correct_index(game, first)
    wrong = (right + 1) % 4

    assert game.answer(first, wrong) is False
    assert game.answer(first, right) is False  # second tap does not change the answer
    game.next()
    second = item(game.keys[1])
    assert game.answer(second, correct_index(game, second)) is True
    game.next()

    assert game.finished
    assert game.score == 1


def test_cannot_skip_a_question_without_answering() -> None:
    game = new_game(count=2)
    game.next()

    assert game.current == 0


def test_language_switch_keeps_question_and_choice_order() -> None:
    game = new_game(count=1)
    key = game.keys[0]
    es = [c.correct for c in game.displayed_choices(item(key, lang="es"))]
    en = [c.correct for c in game.displayed_choices(item(key, lang="en"))]

    assert es == en


def test_questions_deactivated_before_start_are_skipped() -> None:
    def only_existing(keys: Sequence[str]) -> list[QuizItem]:
        return [item(key) for key in keys if key != "q1"]

    game = QuizGame.new(["q0", "q1", "q2"], 3, only_existing, random.Random(1))

    assert sorted(game.keys) == ["q0", "q2"]
    assert len(game.answers) == len(game.correct) == len(game.choice_orders) == 2
