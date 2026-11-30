"""Autos never turn source code into debugger expressions."""

from types import SimpleNamespace

import pytest

from forgem.core.elfinfo import ElfImage, Segment, STB_GLOBAL, STB_LOCAL, Symbol
from forgem.debug.context_variables import discover, image_backed, source_identifiers
from forgem.debug.variables import catalogue


def image():
    elf = ElfImage(40, 0x08000001, 0)
    elf.segments = [Segment(0x20000000, 0x08000000, 64, 4096, 6)]
    elf.objects = [Symbol("s_queue", 0x20000000, 4, 1, STB_LOCAL, "main.c"),
                   Symbol("g_counter", 0x20000004, 4, 1),
                   Symbol("foreign", 0x20000008, 4, 1, STB_LOCAL, "other.c"),
                   Symbol("GPIO", 0x40000000, 4, 1),
                   Symbol("unmapped", 0x21000000, 4, 1)]
    return elf


def test_queue_at_xqueuecreate_and_assert_is_static_not_local():
    elf = image()
    source = "s_queue = xQueueCreate(8, sizeof(uint32_t));\nconfigASSERT(s_queue != NULL);"
    for line in (1, 2):
        rows = discover(source, {"fullname": "/p/main.c", "line": line}, [], catalogue(elf), elf)
        assert [(row.name, row.expression, row.scope) for row in rows] == [
            ("s_queue", "'main.c'::s_queue", "static")]


def test_args_and_locals_shadow_globals_without_changing_scope():
    elf = image()
    variables = [SimpleNamespace(name="s_queue", is_arg=True),
                 SimpleNamespace(name="g_counter", is_arg=False)]
    rows = discover("s_queue + g_counter;", {"file": "main.c", "line": 1}, variables, catalogue(elf), elf)
    assert [(row.expression, row.scope) for row in rows] == [("s_queue", "argument"), ("g_counter", "local")]


def test_constants_calls_strings_comments_types_and_foreign_statics_are_not_candidates():
    elf = image()
    source = ('#define g_counter 9\n'
              '/* s_queue */ printf("s_queue");\n'
              'xQueueCreate(g_counter, foreign, GPIO, unmapped, NULL, uint32_t);')
    assert discover(source, {"file": "main.c", "line": 3}, [], catalogue(elf), elf) == []


def test_member_names_and_function_calls_are_not_turned_into_expressions():
    tokens = source_identifiers("box.g_counter = ptr->s_queue; function(g_counter++);", 1)
    assert tokens == ["box", "ptr", "g_counter"]
    elf = image()
    rows = discover("*s_queue = (int)call(g_counter++);", {"file": "main.c", "line": 1},
                    [], catalogue(elf), elf)
    assert [row.expression for row in rows] == ["'main.c'::s_queue", "g_counter"]
    assert not any("*" in row.expression or "(" in row.expression or "++" in row.expression for row in rows)


def test_sampling_is_bounded_and_prioritizes_the_current_statement():
    elf = image()
    rows = discover("g_counter++;\ns_queue = 0;", {"file": "main.c", "line": 2},
                    [], catalogue(elf), elf, limit=1)
    assert [row.name for row in rows] == ["s_queue"]


@pytest.mark.parametrize("frame", [{"file": "x.s", "line": 1}, {"file": "main.c", "line": "?"}, {}])
def test_unreliable_source_context_is_empty(frame):
    elf = image()
    assert discover("s_queue;", frame, [], catalogue(elf), elf) == []


def test_mmio_absolute_and_function_static_linker_names_never_auto_read():
    elf = image()
    rows = catalogue(elf)
    assert image_backed(rows[0], elf)
    assert all(not image_backed(row, elf) for row in rows if row.name in ("GPIO", "unmapped"))


def test_source_paths_and_function_names_never_become_variable_expressions():
    elf = image()
    assert discover("// s_queue\nfunction();", {"file": "main.c", "line": 2}, [], catalogue(elf), elf) == []


def test_multiline_directives_and_comments_keep_source_line_numbers():
    source = '#define WRAP(value) \\\n s_queue\n/*\n g_counter\n*/\n s_queue;'
    assert source_identifiers(source, 2, radius=0) == []
    assert source_identifiers(source, 4, radius=0) == []
    assert source_identifiers(source, 6, radius=0) == ["s_queue"]


def test_static_filename_cannot_inject_a_debugger_expression():
    elf = image()
    elf.objects[0].file = "bad' + *pointer + 'main.c"
    assert not image_backed(next(row for row in catalogue(elf) if row.name == "s_queue"), elf)
