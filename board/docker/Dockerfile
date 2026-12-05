FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    bc \
    bison \
    build-essential \
    ca-certificates \
    cpio \
    device-tree-compiler \
    dosfstools \
    e2fsprogs \
    flex \
    gcc-arm-linux-gnueabihf \
    git \
    libgnutls28-dev \
    libssl-dev \
    mtools \
    python3 \
    python3-dev \
    python3-setuptools \
    swig \
    u-boot-tools \
    uuid-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /work
