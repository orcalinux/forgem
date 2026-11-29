"""CMSIS-SVD parsing: inheritance, arrays, clusters, field positions, enums."""

import os

import pytest

from forgem.svd.parser import SvdError, decode_fields, parse_int, parse_svd, parse_svd_file

DEMO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forgem", "data", "demo_device.svd")


@pytest.fixture(scope="module")
def dev():
    return parse_svd_file(DEMO)


def test_device_header(dev):
    assert dev.name == "FORGEM_DEMO" and dev.cpu_name == "CM4" and dev.width == 32
    assert [p.name for p in dev.peripherals] == ["GPIOA", "GPIOB", "TIMER0", "TIMER1", "UART0"]


def test_register_properties_inherit(dev):
    gpioa = dev.peripheral("GPIOA")
    mode = gpioa.registers[0]
    assert (mode.name, mode.size, mode.access, mode.reset_value) == ("MODE", 32, "read-write", 0xA8000000)
    idr = gpioa.registers[1]
    assert idr.access == "read-only" and idr.reset_value == 0
    assert gpioa.register_address(gpioa.registers[2]) == 0x40020014


def test_field_positions_three_ways(dev):
    idr = dev.peripheral("GPIOA").registers[1]
    by_name = {f.name: f for f in idr.fields}
    assert (by_name["IDR0"].bit_offset, by_name["IDR0"].bit_width) == (0, 1)  # bitRange
    assert (by_name["IDR1"].bit_offset, by_name["IDR1"].bit_width) == (1, 1)  # lsb/msb
    odr5 = dev.peripheral("GPIOA").registers[2].fields[0]
    assert (odr5.bit_offset, odr5.bit_range, odr5.mask) == (5, "[5]", 0x20)  # bitOffset/bitWidth


def test_field_arrays(dev):
    mode = dev.peripheral("GPIOA").registers[0]
    fields = {f.name: f for f in mode.fields}
    assert sorted(fields) == ["MODE0", "MODE1", "MODE2", "MODE3"]
    assert fields["MODE3"].bit_offset == 6 and fields["MODE3"].bit_range == "[7:6]"
    assert fields["MODE2"].description == "Mode of pin 2"


def test_derived_from_copies_registers(dev):
    a, b = dev.peripheral("GPIOA"), dev.peripheral("GPIOB")
    assert b.base_address == 0x40020400
    assert [r.name for r in b.registers] == [r.name for r in a.registers]
    assert b.description == a.description and b.group_name == "GPIO"
    assert b.registers is not a.registers


def test_peripheral_arrays_and_clusters(dev):
    t1 = dev.peripheral("TIMER1")
    assert t1.base_address == 0x40000400
    names = [(r.name, r.address_offset) for r in t1.registers]
    assert names == [("CTRL", 0), ("CNT", 4), ("CH0_CCR", 0x10), ("CH0_CFG", 0x14), ("CH1_CCR", 0x18),
                     ("CH1_CFG", 0x1C)]
    assert t1.registers[0].size == 16 and t1.registers[0].byte_size == 2
    assert t1.span == (0, 0x20)


def test_decode_fields_with_enums(dev):
    ctrl = dev.peripheral("TIMER0").registers[0]
    decoded = {f.name: (v, text) for f, v, text in decode_fields(ctrl, 0x0B11)}
    assert decoded["EN"] == (1, "1 (Enabled)")
    assert decoded["DIR"] == (1, "1")
    assert decoded["PSC"] == (0xB, "0xB")


@pytest.mark.parametrize("text,value", [("0x1F", 31), ("42", 42), ("#101", 5), ("0b11", 3), ("#1x0", 4),
                                        ("", 0), (None, 0), ("junk", 0), ("1_000", 1000)])
def test_parse_int(text, value):
    assert parse_int(text) == value


def test_letter_dim_index_and_bracket_names():
    xml = """<device><name>X</name><peripherals><peripheral><name>P</name><baseAddress>0x100</baseAddress>
      <registers><register><name>R[%s]</name><dim>3</dim><dimIncrement>4</dimIncrement><dimIndex>A-C</dimIndex>
      <addressOffset>0</addressOffset></register>
      <register><name>S%s</name><dim>2</dim><dimIndex>LO,HI</dimIndex><addressOffset>0x20</addressOffset></register>
      </registers></peripheral></peripherals></device>"""
    regs = parse_svd(xml).peripherals[0].registers
    assert [(r.name, r.address_offset) for r in regs] == [("RA", 0), ("RB", 4), ("RC", 8), ("SLO", 0x20), ("SHI", 0x24)]


def test_errors():
    with pytest.raises(SvdError, match="not valid XML"):
        parse_svd("<device>")
    with pytest.raises(SvdError, match="expected <device>"):
        parse_svd("<pack/>")
    assert parse_svd("<device><name>Empty</name></device>").peripherals == []
