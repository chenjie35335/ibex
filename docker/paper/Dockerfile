# The paper specifies Ubuntu 22.04 and Verilator v5.038.
FROM ubuntu:22.04
ARG DEBIAN_FRONTEND=noninteractive
ARG BUILD_JOBS=2
ARG RUST_VERSION=1.94.1
ARG UV_VERSION=0.9.13
ARG CARGO_MAKE_VERSION=0.37.24
# Compatible Spike API documented by src/csrc/spike_cosim.cc, not a paper version.
ARG SPIKE_REF=ibex-cosim-v0.3
# Repository ci/vars.env toolchain release; provides RV32 GCC + newlib.
ARG RISCV_TOOLCHAIN_VERSION=20220210-1
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo \
    UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed \
    PATH=/opt/cargo/bin:/opt/verilator/bin:/opt/spike/bin:/opt/riscv/bin:/usr/local/bin:/usr/bin:/bin \
    PKG_CONFIG_PATH=/opt/spike/lib/pkgconfig \
    LD_LIBRARY_PATH=/opt/spike/lib \
    EXPECTED_VERILATOR_VERSION=5.038
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
      autoconf automake autotools-dev bison build-essential ca-certificates \
      clang cmake curl device-tree-compiler flex git help2man libboost-all-dev \
      libclang-dev libelf-dev libexpat1-dev libfl-dev libgmp-dev libmpc-dev libmpfr-dev \
      libssl-dev libtool ninja-build patch perl pkg-config python3 python3-pip \
      python3-venv rsync texinfo xz-utils zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN test "$BUILD_JOBS" -ge 1 \
    && python3 -m pip install --no-cache-dir "uv==${UV_VERSION}" \
    && uv python install 3.12 \
    && ln -s "$(uv python find 3.12)" /usr/local/bin/python3 \
    && ln -s /usr/local/bin/python3 /usr/local/bin/python \
    && curl --fail --location --retry 3 https://sh.rustup.rs -o /tmp/rustup-init.sh \
    && sh /tmp/rustup-init.sh -y --profile minimal --default-toolchain "$RUST_VERSION" \
    && cargo install cargo-make --version "$CARGO_MAKE_VERSION" --locked -j "$BUILD_JOBS" \
    && rm /tmp/rustup-init.sh
RUN git clone --depth 1 --branch v5.038 https://github.com/verilator/verilator.git /tmp/verilator \
    && cd /tmp/verilator \
    && git rev-parse HEAD > /opt/verilator-source.commit \
    && autoconf && ./configure --prefix=/opt/verilator \
    && make -j "$BUILD_JOBS" && make install \
    && test "$(verilator --version | awk '{print $2}')" = "$EXPECTED_VERILATOR_VERSION" \
    && rm -rf /tmp/verilator
RUN git clone --depth 1 --branch "$SPIKE_REF" https://github.com/lowRISC/riscv-isa-sim.git /tmp/spike \
    && cd /tmp/spike \
    && git rev-parse HEAD > /opt/spike-source.commit \
    && mkdir build && cd build \
    && ../configure --prefix=/opt/spike --enable-commitlog --enable-misaligned \
    && make -j "$BUILD_JOBS" && make install \
    && pkg-config --exists riscv-riscv riscv-disasm riscv-fdt \
    && rm -rf /tmp/spike
RUN test "$(uname -m)" = x86_64 \
    && curl --fail --location --retry 3 \
      "https://github.com/lowRISC/lowrisc-toolchains/releases/download/${RISCV_TOOLCHAIN_VERSION}/lowrisc-toolchain-gcc-rv32imcb-${RISCV_TOOLCHAIN_VERSION}.tar.xz" \
      -o /tmp/riscv.tar.xz \
    && mkdir -p /opt/riscv \
    && tar -xJf /tmp/riscv.tar.xz --strip-components=1 -C /opt/riscv \
    && riscv32-unknown-elf-gcc --version \
    && rm /tmp/riscv.tar.xz
# Read-only shared toolchains; per-user Cargo/uv caches are mounted at runtime.
RUN chmod -R a+rX /opt \
    && printf 'Verilator=5.038\nSpike=%s\nRust=%s\nuv=%s\nToolchain=%s\n' \
      "$SPIKE_REF" "$RUST_VERSION" "$UV_VERSION" "$RISCV_TOOLCHAIN_VERSION" > /opt/paper-toolchain.txt
# CoreMark's ELF/bin -> VMEM conversion uses srec_cat. Keep this late so adding
# the missing package does not invalidate the expensive toolchain build layers.
RUN apt-get update && apt-get install -y --no-install-recommends srecord \
    && rm -rf /var/lib/apt/lists/* \
    && command -v srec_cat
WORKDIR /workspace
CMD ["bash"]
