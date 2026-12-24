FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979

# O digest fixa a imagem, mas o apt instalaria o compilador do dia da construção.
# O snapshot do Debian fixa os pacotes na mesma data em que a imagem foi gerada.
RUN sed -i \
      -e 's|http://deb.debian.org/debian$|http://snapshot.debian.org/archive/debian/20261218T000000Z|' \
      -e 's|http://deb.debian.org/debian-security$|http://snapshot.debian.org/archive/debian-security/20261218T000000Z|' \
      /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install --yes --no-install-recommends gcc clang lld libc6-dev python3 \
 && rm -rf /var/lib/apt/lists/*
