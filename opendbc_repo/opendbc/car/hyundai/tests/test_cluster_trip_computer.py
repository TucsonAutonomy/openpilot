"""carrot: the cluster's distance to empty and average fuel economy (CLU13) reach CarState, and stay optional."""
import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car import interfaces as interfaces_module
from opendbc.car.hyundai import carstate, hyundaicanfd, interface
from opendbc.car.hyundai.values import CAR, DBC, HyundaiFlags

CLU13 = 0x50C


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


def test_clu13_is_optional_on_the_powertrain_bus(car_interface):
  assert car_interface.can_parsers[Bus.pt].message_states[CLU13].ignore_alive


def test_cluster_values_reach_car_state(car_interface):
  addr, dat, bus = _clu13(CF_Clu_DTE=645, CF_Clu_AvgFCI=18.6, CF_Clu_FuelDispLvl=0)
  CS = car_interface.update([(1_000_000_000, [(addr, dat, bus)])])
  assert CS.fuelRange == 645
  assert CS.fuelEconomy == pytest.approx(18.6, abs=1e-4)


def test_missing_clu13_reads_zero(car_interface):
  CS = car_interface.update([(1_000_000_000, [])])
  assert (CS.fuelRange, CS.fuelEconomy) == (0, 0)


def test_missing_clu13_never_fails_can_validity(car_interface):
  # registered with NaN frequency, so seconds without CLU13 must not mark it invalid
  state = car_interface.can_parsers[Bus.pt].message_states[CLU13]
  assert state.valid(state.first_seen_nanos + 30_000_000_000, False)
