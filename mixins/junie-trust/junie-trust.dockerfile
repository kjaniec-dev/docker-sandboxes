# syntax=docker/dockerfile:1
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS trust
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl libstdc++6 zlib1g \
 && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/sbx-java/jdk /opt/sbx-junie-trust /opt/sbx-dev/java/lib/security \
 && case "$TARGETARCH" in \
      arm64) java_arch=aarch64; java_sha=c37879e0d08eeb1baa69fcbb7758cd455b7b1c0ceab1e2a136ccb1713c530984 ;; \
      amd64) java_arch=x64; java_sha=760f91b22c3efc9bd1b64ff950598231be82928cc807e30691a0e7a2995a62c0 ;; \
      *) exit 1 ;; \
    esac \
 && curl -fsSL "https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%2B2/OpenJDK25U-jdk_${java_arch}_linux_hotspot_25.0.5.1_2.tar.gz" -o /tmp/jdk.tar.gz \
 && printf "%s  %s\n" "$java_sha" /tmp/jdk.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/jdk.tar.gz -C /opt/sbx-java/jdk --strip-components=1 \
 && rm /tmp/jdk.tar.gz \
 && /opt/sbx-java/jdk/bin/jlink --add-modules java.base --no-header-files --no-man-pages --output /opt/sbx-junie-trust/runtime \
 && cp -L /opt/sbx-java/jdk/lib/security/cacerts /opt/sbx-dev/java/lib/security/cacerts \
 && /opt/sbx-junie-trust/runtime/bin/java --version \
 && /opt/sbx-junie-trust/runtime/bin/keytool -list -keystore /opt/sbx-dev/java/lib/security/cacerts -storepass changeit >/dev/null \
 && test ! -e /opt/sbx-junie-trust/runtime/bin/javac \
 && chmod -R a+rX /opt/sbx-junie-trust /opt/sbx-dev/java
# Retain the established Junie truststore path so existing instances still work.
# Do not export the build-stage JDK, JAVA_HOME, PATH, Maven or Gradle.
FROM scratch
COPY --from=trust /opt/sbx-junie-trust /opt/sbx-junie-trust
COPY --from=trust /opt/sbx-dev/java/lib/security/cacerts /opt/sbx-dev/java/lib/security/cacerts
