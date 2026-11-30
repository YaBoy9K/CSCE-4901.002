FROM alpine:latest

RUN apk add --no-cache \
    iproute2 \
    iputils \
    bind-tools \
    curl \
    openssh \
    sudo

RUN adduser -D student \
    && echo 'student:student' | chpasswd \
    && echo 'student ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/student

RUN mkdir -p /run/sshd

CMD ["sleep", "infinity"]
