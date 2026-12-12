# syntax=docker/dockerfile:1
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS sdk
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl unzip libstdc++6 zlib1g libfreetype6 fontconfig \
 && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/sbx-java/jdk /opt/sbx-java/maven /opt/sbx-java/bin \
 && case "$TARGETARCH" in \
      arm64) java_arch=aarch64; java_sha=c37879e0d08eeb1baa69fcbb7758cd455b7b1c0ceab1e2a136ccb1713c530984 ;; \
      amd64) java_arch=x64; java_sha=760f91b22c3efc9bd1b64ff950598231be82928cc807e30691a0e7a2995a62c0 ;; \
      *) exit 1 ;; \
    esac \
 && curl -fsSL "https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%2B2/OpenJDK25U-jdk_${java_arch}_linux_hotspot_25.0.5.1_2.tar.gz" -o /tmp/jdk.tar.gz \
 && printf "%s  %s\n" "$java_sha" /tmp/jdk.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/jdk.tar.gz -C /opt/sbx-java/jdk --strip-components=1 \
 && rm /tmp/jdk.tar.gz \
 && curl -fsSL https://archive.apache.org/dist/maven/maven-3/3.10.3/binaries/apache-maven-3.10.3-bin.tar.gz -o /tmp/maven.tar.gz \
 && printf "%s  %s\n" b1700e1b386c37af31b844749c33b478b7074646af6bd7f399eede47538176a1 /tmp/maven.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/maven.tar.gz -C /opt/sbx-java/maven --strip-components=1 \
 && rm /tmp/maven.tar.gz \
 && curl -fsSL https://services.gradle.org/distributions/gradle-9.9.4-bin.zip -o /tmp/gradle.zip \
 && printf "%s  %s\n" b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b /tmp/gradle.zip | sha256sum -c - \
 && unzip -q /tmp/gradle.zip -d /opt/sbx-java \
 && rm /tmp/gradle.zip \
 && ln -s ../jdk/bin/java /opt/sbx-java/bin/java \
 && ln -s ../jdk/bin/javac /opt/sbx-java/bin/javac \
 && ln -s ../jdk/bin/jar /opt/sbx-java/bin/jar \
 && ln -s ../jdk/bin/keytool /opt/sbx-java/bin/keytool \
 && ln -s ../maven/bin/mvn /opt/sbx-java/bin/mvn \
 && ln -s ../gradle-9.9.4/bin/gradle /opt/sbx-java/bin/gradle \
 && mkdir -p /out/usr/local/bin \
 && for tool in java javac jar keytool mvn gradle; do ln -s "/opt/sbx-java/bin/$tool" "/out/usr/local/bin/$tool"; done \
 && chmod -R a+rX /opt/sbx-java
ENV JAVA_HOME=/opt/sbx-java/jdk PATH=/opt/sbx-java/bin:$PATH
RUN set -eu; \
    java --version; javac --version; mvn --version; gradle --version; \
    tmp="$(mktemp -d)"; \
    printf '%s\n' 'class Smoke { public static void main(String[] args) { System.out.println(42); } }' > "$tmp/Smoke.java"; \
    javac "$tmp/Smoke.java"; \
    test "$(java -cp "$tmp" Smoke)" = 42; \
    rm -rf "$tmp"
FROM scratch
ENV PATH=/opt/sbx-java/bin \
    JAVA_HOME=/opt/sbx-java/jdk \
    JAVA25_HOME=/opt/sbx-java/jdk
COPY --from=sdk /opt/sbx-java /opt/sbx-java
COPY --from=sdk /out/ /
