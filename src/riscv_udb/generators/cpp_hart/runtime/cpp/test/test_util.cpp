
#include <catch2/catch_test_macros.hpp>
#include <udb/defines.hpp>
#include <udb/hart_factory.hxx>
#include <udb/iss_soc_model.hpp>
#include <udb/util.hpp>

using namespace udb;

TEST_CASE("concat", "[util]") {
  Bits<4> a{0x1};
  Bits<4> b{0x2};
  Bits<4> c{0x3};
  REQUIRE(concat(a, b, c) == 0x123_b);
}

// Regression test for highest_set_bit(0), the return code from which,
// when cast with `$signed`, needs to be -1.
static const std::string cfg_yaml = R"(
$schema: config_schema.json#
kind: architecture configuration
type: fully configured
name: rv64-highest-set-bit-test
description: For highest_set_bit() testing

implemented_extensions:
  - [I, "2.1"]

params:
  MXLEN: 64
)";

TEST_CASE("highest_set_bit(0) returns -1", "[util]") {
  IssSocModel soc(1024 * 1024, 0);
  auto* hart_base = HartFactory::create("rv64", 0, cfg_yaml, soc);
  auto* hart = static_cast<Rv64_Hart<IssSocModel>*>(hart_base);

  REQUIRE(hart->highest_set_bit(Bits<64>{0}).make_signed() == SignedBits<8>{-1});

  delete hart_base;
}

TEST_CASE("highest_set_bit finds the top set bit", "[util]") {
  IssSocModel soc(1024 * 1024, 0);
  auto* hart_base = HartFactory::create("rv64", 0, cfg_yaml, soc);
  auto* hart = static_cast<Rv64_Hart<IssSocModel>*>(hart_base);

  REQUIRE(hart->highest_set_bit(Bits<64>{0x1}) == Bits<8>{0});
  REQUIRE(hart->highest_set_bit(Bits<64>{0x8000000000000000ULL}) == Bits<8>{63});

  delete hart_base;
}

// Regression test: accesses outside RAM, such as a store to a CLINT below the
// RAM base, used to index past the memory buffer and crash the ISS.
TEST_CASE("IssSocModel ignores accesses outside RAM", "[util]") {
  constexpr uint64_t base = 0x80000000;
  constexpr uint64_t size = 0x1000;
  IssSocModel soc(size, base);

  soc.write_physical_memory_64(base, 0x0123456789abcdef);
  REQUIRE(soc.read_physical_memory_64(base) == 0x0123456789abcdef);
  soc.write_physical_memory_32(base + size - 4, 0xdeadbeef);
  REQUIRE(soc.read_physical_memory_32(base + size - 4) == 0xdeadbeef);

  // below RAM, past its end, and straddling its last byte
  for (uint64_t addr : {uint64_t{0x02000000}, base - 1, base + size, base + size - 4,
                        ~uint64_t{0} - 3}) {
    soc.write_physical_memory_64(addr, ~uint64_t{0});
    REQUIRE(soc.read_physical_memory_64(addr) == 0);
  }
  REQUIRE(soc.read_physical_memory_32(base + size - 4) == 0xdeadbeef);
  REQUIRE(soc.read_physical_memory_64(base) == 0x0123456789abcdef);
}
