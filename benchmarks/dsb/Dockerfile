# Builds the DSB data and query generators. DSB needs a compiler no newer than Ubuntu 20.04's.
FROM ubuntu:20.04

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       bison ca-certificates flex gcc git libc6-dev make \
    && rm -rf /var/lib/apt/lists/*

# A fixed commit, so everyone generates the same data.
ARG DSB_COMMIT=ec9a156ceee923db1114cbe388f6183b53d49787
RUN git init -q /dsb \
    && git -C /dsb fetch -q --depth 1 https://github.com/microsoft/dsb.git "$DSB_COMMIT" \
    && git -C /dsb checkout -q FETCH_HEAD

# -fsigned-char: the C code assumes `char` can be negative. That is true on Intel but not
# on ARM (Apple Silicon), where the generator could otherwise produce wrong data.
WORKDIR /dsb/code/tools
RUN make -f makefile LINUX_CFLAGS="-g -Wall -fcommon -fsigned-char" dsdgen dsqgen distcomp tpcds.idx

COPY generate.sh /usr/local/bin/generate.sh
ENTRYPOINT ["bash", "/usr/local/bin/generate.sh"]
