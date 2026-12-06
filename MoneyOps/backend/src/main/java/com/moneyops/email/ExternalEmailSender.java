package com.moneyops.email;

import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import jakarta.mail.internet.MimeMessage;
import lombok.RequiredArgsConstructor;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Component;

/**
 * Isolates the SMTP provider behind a circuit breaker so a slow or failing mail
 * server cannot exhaust request threads.
 */
@Component
@RequiredArgsConstructor
public class ExternalEmailSender {

    private final JavaMailSender mailSender;

    public MimeMessage createMimeMessage() {
        return mailSender.createMimeMessage();
    }

    @CircuitBreaker(name = "email", fallbackMethod = "sendFallback")
    public void send(MimeMessage message) {
        mailSender.send(message);
    }

    private void sendFallback(MimeMessage message, Exception cause) {
        throw new IllegalStateException(
                "Email delivery temporarily unavailable: " + cause.getMessage(), cause);
    }
}
