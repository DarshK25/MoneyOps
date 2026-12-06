package com.moneyops.config;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class CorsConfigTest {

    @Test
    void parsesCommaSeparatedOriginsAndDropsBlanks() {
        assertThat(CorsConfig.parseOrigins(" https://app.moneyops.in , , https://admin.moneyops.in "))
                .containsExactly("https://app.moneyops.in", "https://admin.moneyops.in");
    }

    @Test
    void rejectsWildcardBecauseCredentialsAreEnabled() {
        assertThatThrownBy(() -> CorsConfig.parseOrigins("https://app.moneyops.in,*"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("cannot contain '*'");
    }

    @Test
    void productionDropsLoopbackOrigins() {
        String[] origins = {"http://localhost:3000", "https://app.moneyops.in", "http://127.0.0.1:5173"};

        assertThat(CorsConfig.filterForEnvironment(origins, "production"))
                .containsExactly("https://app.moneyops.in");
        assertThat(CorsConfig.filterForEnvironment(origins, "development"))
                .containsExactly(origins);
    }
}
