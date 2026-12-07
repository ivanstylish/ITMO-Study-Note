package edu.lab.city.web;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.*;
import edu.lab.city.dto.CityImportInput;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.util.List;
import java.util.Locale;

@Component
public class JsonImportParser {
    private final ObjectReader reader;

    public JsonImportParser(ObjectMapper json) {
        reader = json.readerFor(new TypeReference<List<CityImportInput>>() {})
            .with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .without(DeserializationFeature.ACCEPT_FLOAT_AS_INT)
            .with(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
    }

    public List<CityImportInput> parse(MultipartFile file) {
        String filename = file.getOriginalFilename();
        if (file.isEmpty() || filename == null
            || !filename.toLowerCase(Locale.ROOT).endsWith(".json")) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Выберите файл JSON.");
        }
        if (file.getSize() > 1024 * 1024) {
            throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "Размер файла превышает 1 МБ.");
        }
        try (var stream = file.getInputStream()) {
            List<CityImportInput> rows = reader.readValue(stream);
            if (rows == null || rows.isEmpty() || rows.size() > 1000) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Добавьте от 1 до 1000 записей.");
            }
            return rows;
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Проверьте структуру файла JSON.");
        }
    }
}
