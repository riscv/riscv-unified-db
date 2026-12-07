# frozen_string_literal: true

require "udb/resolver"
require 'json'
require 'tempfile'

directory "#{$root}/gen/go"
directory "#{$root}/gen/c_header"
directory "#{$root}/gen/sverilog"

def with_resolved_exception_codes(cfg_arch)
  # Process ERB templates in exception codes using Ruby ERB processing
  resolved_exception_codes = []

  # Collect all exception codes from extensions and resolve ERB templates
  cfg_arch.extensions.each do |ext|
    ext.exception_codes.each do |ecode|
      # Use Ruby's ERB processing to resolve templates in exception names
      resolved_name = cfg_arch.render_erb(
        ecode.name,
        "exception code name: #{ecode.name}"
      )

      resolved_exception_codes << {
        "num"  => ecode.num,
        "name" => resolved_name,
        "var"  => ecode.var,
        "ext"  => ext.name
      }
    end
  end

  # Write resolved exception codes to a temporary JSON file
  tempfile = Tempfile.new(["resolved_exception_codes", ".json"])
  tempfile.write(JSON.pretty_generate(resolved_exception_codes))
  tempfile.flush

  begin
    yield tempfile.path # Run the generator script
  ensure
    tempfile.close
    tempfile.unlink
  end
end

namespace :gen do
  desc <<~DESC
    Generate Go code from RISC-V instruction and CSR definitions

    Options:
     * CONFIG - Configuration name (defaults to "_")
     * OUTPUT_DIR - Output directory for generated Go code (defaults to "#{$root}/gen/go")
  DESC
  task go: "#{$root}/gen/go" do
    config_name = ENV["CONFIG"] || "_"
    output_dir = ENV["OUTPUT_DIR"] || "#{$root}/gen/go/"

    # Ensure the output directory exists
    FileUtils.mkdir_p output_dir

    # Get the arch paths based on the config
    resolver = Udb::Resolver.new
    cfg_arch = resolver.cfg_arch_for(config_name)
    inst_dir = cfg_arch.path / "inst"
    csr_dir = cfg_arch.path / "csr"

    # Run the Go generator script
    # Note: The script uses --output not --output-dir
    sh "uv run #{$root}/backends/generators/Go/go_generator.py --inst-dir=#{inst_dir} --csr-dir=#{csr_dir} --output=#{output_dir}inst.go"
  end

  desc <<~DESC
    Generate C encoding header from RISC-V instruction and CSR definitions
    This is used by Spike, ACTs and the Sail Model

    Options:
     * CONFIG - Configuration name (defaults to "_")
     * OUTPUT_DIR - Output directory for generated C Header headers (defaults to "#{$root}/gen/c_header")
  DESC
  task c_header: "#{$root}/gen/c_header" do
    config_name = ENV["CONFIG"] || "_"
    output_dir = ENV["OUTPUT_DIR"] || "#{$root}/gen/c_header/"

    # Ensure the output directory exists
    FileUtils.mkdir_p output_dir

    # Get the arch paths based on the config
    resolver = Udb::Resolver.new
    cfg_arch = resolver.cfg_arch_for(config_name)
    inst_dir = cfg_arch.path / "inst"
    csr_dir = cfg_arch.path / "csr"
    ext_dir = cfg_arch.path / "ext"

    with_resolved_exception_codes(cfg_arch) do |resolved_codes|
      sh "uv run #{$root}/backends/generators/c_header/generate_encoding.py " \
         "--inst-dir=#{inst_dir} --csr-dir=#{csr_dir} --ext-dir=#{ext_dir} " \
         "--resolved-codes=#{resolved_codes} " \
         "--output=#{output_dir}encoding.out.h --include-all"
    end
  end

  desc <<~DESC
    Generate SystemVerilog package from RISC-V instruction and CSR definitions

    Options:
     * CONFIG - Configuration name (defaults to "_")
     * OUTPUT_DIR - Output directory for generated SystemVerilog code (defaults to "#{$root}/gen/sverilog")
  DESC
  task sverilog: "#{$root}/gen/sverilog" do
    config_name = ENV["CONFIG"] || "_"
    output_dir = ENV["OUTPUT_DIR"] || "#{$root}/gen/sverilog/"

    # Ensure the output directory exists
    FileUtils.mkdir_p output_dir

    # Get the arch paths based on the config
    resolver = Udb::Resolver.new
    cfg_arch = resolver.cfg_arch_for(config_name)
    inst_dir = cfg_arch.path / "inst"
    csr_dir = cfg_arch.path / "csr"
    ext_dir = cfg_arch.path / "ext"

    with_resolved_exception_codes(cfg_arch) do |resolved_codes|
      sh "uv run #{$root}/backends/generators/sverilog/sverilog_generator.py " \
         "--inst-dir=#{inst_dir} --csr-dir=#{csr_dir} --ext-dir=#{ext_dir} " \
         "--resolved-codes=#{resolved_codes} " \
         "--output=#{output_dir}riscv_decode_package.svh --include-all"
    end
  end
end

C_HEADER_OUTPUT = "#{$root}/gen/c_header/encoding.out.h"
C_HEADER_GOLDEN = "#{$root}/tests/golden/encoding.out.golden.h"

# The C header golden is built from the default config in the default output directory
def check_c_header_golden_env
  return if ENV.fetch("CONFIG", "_") == "_" && !ENV.key?("OUTPUT_DIR")

  raise "The C header golden uses the default config and output directory; unset CONFIG and OUTPUT_DIR"
end

namespace :chore do
  desc "Update golden C encoding header"
  task :update_golden_c_header do
    check_c_header_golden_env
    Rake::Task["gen:c_header"].invoke
    cp C_HEADER_OUTPUT, C_HEADER_GOLDEN
  end
end

namespace :test do
  desc "Check the generated C encoding header against the stored golden output"
  task :c_header do
    check_c_header_golden_env
    Rake::Task["gen:c_header"].invoke

    sh "diff -u #{C_HEADER_GOLDEN} #{C_HEADER_OUTPUT}" do |ok, _res|
      if ok
        puts "PASSED"
      else
        warn <<~MSG

          The generated C encoding header has changed. If this is expected, run:

          ./do chore:update_golden_c_header
          git add tests/golden/encoding.out.golden.h

          And commit.
        MSG
        exit 1
      end
    end
  end
end
