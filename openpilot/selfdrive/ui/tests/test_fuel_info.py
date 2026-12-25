import importlib.util
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

FUEL_INFO_PATH = Path(__file__).parents[1] / "onroad" / "fuel_info.py"
CHAR_WIDTH = 0.6  # stub text width per character, as a fraction of the font size


@pytest.fixture
def fuel(monkeypatch):
  @dataclass(frozen=True)
  class Color:
    r: int
    g: int
    b: int
    a: int

  @dataclass
  class Rectangle:
    x: float
    y: float
    width: float
    height: float

  @dataclass
  class Vector2:
    x: float
    y: float

  calls = []
  raylib = types.ModuleType("pyray")
  raylib.Color, raylib.Rectangle, raylib.Vector2 = Color, Rectangle, Vector2
  raylib.WHITE = Color(255, 255, 255, 255)
  raylib.draw_rectangle_rounded = lambda rect, *args: calls.append(("fill", rect))
  raylib.draw_rectangle_rounded_lines_ex = lambda rect, *args: calls.append(("line", rect))
  raylib.draw_line_ex = lambda start, end, thick, color: calls.append(("divider", start, end))

  def measure(font, text, size):
    return Vector2(len(text) * size * CHAR_WIDTH, size)

  def draw_text(text, x, y, size, color, **kwargs):
    calls.append(("text", text, x, y, size, kwargs["align"]))

  monkeypatch.setitem(sys.modules, "pyray", raylib)
  monkeypatch.setitem(sys.modules, "openpilot.system.ui.lib.text_measure", SimpleNamespace(measure_text_cached=measure))
  monkeypatch.setitem(sys.modules, "openpilot.system.ui.lib.text_draw", SimpleNamespace(draw_text_ui_style=draw_text))
  spec = importlib.util.spec_from_file_location(f"_test_fuel_info_{id(calls)}", FUEL_INFO_PATH)
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module, calls


def texts(calls):
  return [c for c in calls if c[0] == "text"]


def test_items_format_and_skip_unreported_values(fuel):
  module, _ = fuel
  assert module.fuel_info_items(645.0, 18.64) == [("주행 가능", "645", "km"), ("평균 연비", "18.6", "km/L")]
  assert module.fuel_info_items(0.0, 18.6) == [("평균 연비", "18.6", "km/L")]
  assert module.fuel_info_items(645.0, 0.0) == [("주행 가능", "645", "km")]
  assert module.fuel_info_items(0.0, -1.0) == []
  assert module.fuel_info_items(645.0, 18.6, -3.0) == [("바깥 기온", "-3", "°C"), ("주행 가능", "645", "km"), ("평균 연비", "18.6", "km/L")]
  assert module.fuel_info_items(0.0, 0.0, 0.0) == [("바깥 기온", "0", "°C")]  # freezing point is a reading, not "missing"


@pytest.mark.parametrize(("temp", "text"), [(-12.0, "-12"), (-3.0, "-3"), (-2.5, "-2"), (-1.0, "-1"), (-0.5, "0"), (0.5, "1"), (27.0, "27")])
def test_temperature_is_whole_degrees_without_a_negative_zero(fuel, temp, text):
  module, _ = fuel
  assert module.fuel_info_items(0, 0, temp) == [("바깥 기온", text, "°C")]


def test_nothing_is_drawn_without_values(fuel):
  module, calls = fuel
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), [], None, None, 1030)
  assert calls == []


def test_box_sits_in_the_bottom_right_corner(fuel):
  module, calls = fuel
  rect = module.rl.Rectangle(30, 30, 2100, 1020)
  module.draw_fuel_info(rect, module.fuel_info_items(645, 18.6), None, None, 1030)

  box = calls[0][1]
  assert calls[0][0] == "fill" and calls[1] == ("line", box)
  assert box.x + box.width == pytest.approx(rect.x + rect.width - module.BOX_RIGHT_MARGIN)
  assert box.y + box.height == pytest.approx(1030)
  assert box.height == module.BOX_ROW_HEIGHT * 2 + module.BOX_PAD
  assert [c[1] for c in texts(calls)] == ["주행 가능", "km", "645", "평균 연비", "km/L", "18.6"]
  assert len([c for c in calls if c[0] == "divider"]) == 1


def test_values_sit_right_aligned_before_their_units_on_one_baseline(fuel):
  module, calls = fuel
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), module.fuel_info_items(645, 18.6), None, None, 1030)
  box = calls[0][1]
  for row in (texts(calls)[0:3], texts(calls)[3:6]):
    (_, label, label_x, label_y, label_size, _), (_, unit, unit_x, unit_y, unit_size, _), \
      (_, value, value_x, value_y, value_size, _) = row
    assert label_x == pytest.approx(box.x + module.BOX_PAD)
    assert unit_x + len(unit) * unit_size * CHAR_WIDTH == pytest.approx(box.x + box.width - module.BOX_PAD)
    assert value_x + len(value) * value_size * CHAR_WIDTH + module.UNIT_GAP == pytest.approx(unit_x)
    # the stub font has no glyph metrics, so the default baseline fraction applies
    baselines = {round(y + module.DEFAULT_BASELINE * size, 6) for y, size in ((label_y, label_size), (unit_y, unit_size), (value_y, value_size))}
    assert len(baselines) == 1
  assert all(c[5] == "left_top" for c in texts(calls))


def test_box_width_does_not_follow_every_digit(fuel):
  module, calls = fuel
  rect = module.rl.Rectangle(30, 30, 2100, 1020)

  def width(fuel_range, fuel_economy):
    calls.clear()
    module.draw_fuel_info(rect, module.fuel_info_items(fuel_range, fuel_economy), None, None, 1030)
    return calls[0][1].width

  assert width(645, 18.6) == width(85, 9.4) == width(999, 99.9)
  assert width(1023, 18.6) == width(645, 18.6)  # the economy row is still the widest
  assert width(1023, 0) > width(645, 0)  # only past its template does a row widen the box


def test_single_value_draws_one_row_without_a_divider(fuel):
  module, calls = fuel
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), module.fuel_info_items(645, 0), None, None, 1030)
  assert calls[0][1].height == module.BOX_ROW_HEIGHT + module.BOX_PAD
  assert [c[1] for c in texts(calls)] == ["주행 가능", "km", "645"]
  assert not [c for c in calls if c[0] == "divider"]


def test_temperature_adds_a_row_on_top_and_leaves_the_others_in_place(fuel):
  module, calls = fuel
  rect = module.rl.Rectangle(30, 30, 2100, 1020)
  module.draw_fuel_info(rect, module.fuel_info_items(645, 18.6), None, None, 1030)
  two_rows, two_rows_box = texts(calls), calls[0][1]
  calls.clear()
  module.draw_fuel_info(rect, module.fuel_info_items(645, 18.6, -3.0), None, None, 1030)

  box = calls[0][1]
  assert (box.x, box.width, box.y + box.height) == (two_rows_box.x, two_rows_box.width, two_rows_box.y + two_rows_box.height)
  assert box.height == module.BOX_ROW_HEIGHT * 3 + module.BOX_PAD
  assert [c[1] for c in texts(calls)[:3]] == ["바깥 기온", "°C", "-3"]
  assert texts(calls)[3:] == two_rows
  assert len([c for c in calls if c[0] == "divider"]) == 2


def test_navigation_line_shortens_the_labels_of_three_values(fuel):
  module, calls = fuel
  nav = module.rl.Rectangle(1330, 740, 790, 300)
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), module.fuel_info_items(645, 18.6, -3.0), None, nav, 1030)

  line = calls[0][1]
  assert [c[1] for c in texts(calls)] == ["기온", "-3", "°C", "주행", "645", "km", "연비", "18.6", "km/L"]
  assert {c[4] for c in texts(calls)} == {module.LINE_LABEL_SIZE, module.LINE_VALUE_SIZE}  # the text is not made smaller
  assert len([c for c in calls if c[0] == "divider"]) == 2
  assert line.x + line.width == nav.x + nav.width
  assert (line.y + line.height, line.height) == (nav.y - module.LINE_GAP, module.LINE_HEIGHT)
  assert texts(calls)[0][2] >= line.x + module.LINE_PAD - 1e-6


def test_navigation_moves_the_values_to_one_line_as_wide_as_its_box(fuel):
  module, calls = fuel
  nav = module.rl.Rectangle(1330, 740, 790, 300)
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), module.fuel_info_items(645, 18.6), None, nav, 1030)

  line = calls[0][1]
  assert (line.x, line.width) == (nav.x, nav.width)
  assert line.y + line.height == nav.y - module.LINE_GAP
  assert line.height == module.LINE_HEIGHT
  assert [c[1] for c in texts(calls)] == ["주행 가능", "645", "km", "평균 연비", "18.6", "km/L"]
  divider = [c for c in calls if c[0] == "divider"]
  assert len(divider) == 1 and divider[0][1].x == divider[0][2].x  # one vertical divider between the values
  first, last = texts(calls)[0], texts(calls)[-1]
  left_gap = first[2] - line.x
  right_gap = line.x + line.width - (last[2] + len(last[1]) * last[4] * CHAR_WIDTH)
  assert left_gap == pytest.approx(right_gap)  # content centred


def test_line_grows_left_when_wider_than_the_navigation_box(fuel):
  module, calls = fuel
  nav = module.rl.Rectangle(1830, 740, 290, 300)
  module.draw_fuel_info(module.rl.Rectangle(30, 30, 2100, 1020), module.fuel_info_items(645, 18.6), None, nav, 1030)
  line = calls[0][1]
  assert line.width > nav.width
  assert line.x + line.width == nav.x + nav.width
