"""carrot: the cluster's distance to empty and fuel economy (CLU13) and outside temperature (DATC11) reach CarState, and stay optional."""
import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car import interfaces as interfaces_module
from opendbc.car.hyundai import carstate, hyundaicanfd, interface
from opendbc.car.hyundai.values import CAR, DBC, HyundaiFlags

CLU13 = 0x50C
DATC11 = 0x44


@pytest.fixture(params=[True, False], ids=["cc_only", "scc"])
def car_interface(monkeypatch, request):
  values = {"FingerPrints": repr(gen_empty_fingerprint()), "HyundaiCcOnly": int(request.param)}

  class Params:
    def get_int(self, key):
      return int(values.get(key, 0))

    def get_bool(self, key):
      return bool(values.get(key, False))

    def get(self, key):
      return values.get(key, "")

    def put_bool(self, key, value):
      pass

    def put_int(self, key, value):
      pass

    def put(self, key, value):
      pass

  for module in (interface, hyundaicanfd, carstate, interfaces_module):
    monkeypatch.setattr(module, "Params", Params)
  CP = interface.CarInterface.get_params(CAR.HYUNDAI_TUCSON, gen_empty_fingerprint(), [], False, False, False)
  assert bool(CP.flags & HyundaiFlags.CC_ONLY_CAR) == request.param
  return interface.CarInterface(CP)


def _clu13(**values):
  return CANPacker(DBC[CAR.HYUNDAI_TUCSON][Bus.pt]).make_can_msg("CLU13", 0, values)


def _datc11(raw_temp):
  return DATC11, bytes([0, 0, 0, raw_temp, 0, 0, 0, 0]), 0


@pytest.mark.parametrize("address", [CLU13, DATC11])
def test_messages_are_optional_on_the_powertrain_bus(car_interface, address):
  assert car_interface.can_parsers[Bus.pt].message_states[address].ignore_alive


def test_cluster_values_reach_car_state(car_interface):
  addr, dat, bus = _clu13(CF_Clu_DTE=645, CF_Clu_AvgFCI=18.6, CF_Clu_FuelDispLvl=0)
  CS = car_interface.update([(1_000_000_000, [(addr, dat, bus)])])
  assert CS.fuelRange == 645
  assert CS.fuelEconomy == pytest.approx(18.6, abs=1e-4)


def test_missing_clu13_reads_zero(car_interface):
  CS = car_interface.update([(1_000_000_000, [])])
  assert (CS.fuelRange, CS.fuelEconomy) == (0, 0)


@pytest.mark.parametrize("address", [CLU13, DATC11])
def test_missing_messages_never_fail_can_validity(car_interface, address):
  # registered with NaN frequency, so seconds without them must not mark CAN invalid
  state = car_interface.can_parsers[Bus.pt].message_states[address]
  assert state.valid(state.first_seen_nanos + 30_000_000_000, False)


# 76 is what the Tucson sent while its cluster showed -3
@pytest.mark.parametrize(("raw", "temp"), [(76, -3.0), (82, 0.0), (77, -2.5), (2, -40.0), (136, 27.0), (202, 60.0)])
def test_outside_temperature_reaches_car_state(car_interface, raw, temp):
  CS = car_interface.update([(1_000_000_000, [_datc11(raw)])])
  assert CS.outsideTempValid
  assert CS.outsideTemp == temp


@pytest.mark.parametrize("frames", [[], [_datc11(0x00)], [_datc11(0xFF)]], ids=["missing", "unfilled", "all_ones"])
def test_missing_or_unfilled_outside_temperature_is_not_valid(car_interface, frames):
  CS = car_interface.update([(1_000_000_000, frames)])
  assert not CS.outsideTempValid
  assert CS.outsideTemp == 0
