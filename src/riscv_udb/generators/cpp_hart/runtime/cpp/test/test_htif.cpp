// Copyright (c) 2026 Contributors to the RISCV UnifiedDB
// SPDX-License-Identifier: BSD-3-Clause-Clear

#include <catch2/catch_test_macros.hpp>
#include <cstdint>
#include <udb/htif.hpp>
#include <udb/iss_soc_model.hpp>

TEST_CASE("HTIF clears tohost after handling consecutive commands", "[htif]") {
  constexpr uint64_t kMemBase = 0x80000000ULL;
  constexpr uint64_t kMemSize = 0x1000ULL;
  constexpr uint64_t kToHost = kMemBase + 0x100ULL;
  constexpr uint64_t kFromHost = kMemBase + 0x140ULL;

  // Device 1 (BCD), command 1 (WRITE), payload ASCII byte.
  constexpr uint64_t kBcdWriteA = 0x0101000000000041ULL;
  constexpr uint64_t kBcdWriteB = 0x0101000000000042ULL;

  udb::IssSocModel soc(kMemSize, kMemBase);
  HostTargetInterface htif(&soc, kToHost, kFromHost, 0, 0);

  soc.write_physical_memory_64(kToHost, kBcdWriteA);
  REQUIRE(soc.read_physical_memory_64(kToHost) == 0);

  soc.write_physical_memory_64(kToHost, kBcdWriteB);
  REQUIRE(soc.read_physical_memory_64(kToHost) == 0);
}

TEST_CASE("HTIF clears tohost before syscall Pass/Fail throws", "[htif]") {
  constexpr uint64_t kMemBase = 0x80000000ULL;
  constexpr uint64_t kMemSize = 0x1000ULL;
  constexpr uint64_t kToHost = kMemBase + 0x100ULL;
  constexpr uint64_t kFromHost = kMemBase + 0x140ULL;

  udb::IssSocModel soc(kMemSize, kMemBase);
  HostTargetInterface htif(&soc, kToHost, kFromHost, 0, 0);

  REQUIRE_THROWS_AS(soc.write_physical_memory_64(kToHost, 1ULL),
                    SysCallDevice::Pass);
  REQUIRE(soc.read_physical_memory_64(kToHost) == 0);

  REQUIRE_THROWS_AS(soc.write_physical_memory_64(kToHost, 3ULL),
                    SysCallDevice::Fail);
  REQUIRE(soc.read_physical_memory_64(kToHost) == 0);
}

TEST_CASE("HTIF ignores zero writes to tohost", "[htif]") {
  constexpr uint64_t kMemBase = 0x80000000ULL;
  constexpr uint64_t kMemSize = 0x1000ULL;
  constexpr uint64_t kToHost = kMemBase + 0x100ULL;
  constexpr uint64_t kFromHost = kMemBase + 0x140ULL;

  udb::IssSocModel soc(kMemSize, kMemBase);
  HostTargetInterface htif(&soc, kToHost, kFromHost, 0, 0);

  soc.write_physical_memory_64(kToHost, 0ULL);
  REQUIRE(soc.read_physical_memory_64(kToHost) == 0);
}
