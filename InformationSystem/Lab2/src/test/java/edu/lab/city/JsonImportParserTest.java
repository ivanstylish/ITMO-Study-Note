package edu.lab.city;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import edu.lab.city.web.JsonImportParser;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.*;

class JsonImportParserTest {
    private final JsonImportParser parser = new JsonImportParser(new ObjectMapper()
        .findAndRegisterModules().enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES));

    @Test
    void preservesNestedFieldsAndIntegerPrecision() throws Exception {
        var file = new MockMultipartFile("file", "valid.json", "application/json",
            Files.readAllBytes(Path.of("examples", "valid.json")));
        var rows = parser.parse(file);
        assertThat(rows).hasSize(2);
        assertThat(rows.get(0).population()).isEqualTo(9007199254740993L);
        assertThat(rows.get(0).governor().birthday()).isNotNull();
        assertThat(rows.get(1).governor()).isNull();
    }

    @Test
    void rejectsInvalidJsonShapeAndNonIntegerInput() {
        for (String content : new String[] {
            "null", "[]", "{}", "[{}] []", "[{\"name\":1,\"name\":2}]",
            "[{\"creationDate\":\"2020-01-01\"}]", "[{\"coordinates\":{\"x\":2.3}}]"
        }) {
            assertThatThrownBy(() -> parser.parse(file("test.json", content)))
                .isInstanceOf(ResponseStatusException.class);
        }
        assertThatThrownBy(() -> parser.parse(file("test.csv", "[{}]")))
            .isInstanceOf(ResponseStatusException.class);
        assertThatThrownBy(() -> parser.parse(new MockMultipartFile("file", "large.json",
            "application/json", new byte[1024 * 1024 + 1])))
            .isInstanceOfSatisfying(ResponseStatusException.class,
                error -> assertThat(error.getStatusCode().value()).isEqualTo(413));
    }

    private MockMultipartFile file(String filename, String contents) {
        return new MockMultipartFile("file", filename, "application/json",
            contents.getBytes(StandardCharsets.UTF_8));
    }
}
