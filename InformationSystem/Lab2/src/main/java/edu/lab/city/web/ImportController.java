package edu.lab.city.web;

import edu.lab.city.dto.Requests.Page;
import edu.lab.city.service.CityService;
import edu.lab.city.service.ImportHistory;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartHttpServletRequest;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.util.WebUtils;

@RestController
@RequestMapping("/api/imports")
public class ImportController {
    public record Receipt(long id, int createdCount) {}

    private static final org.slf4j.Logger LOG = org.slf4j.LoggerFactory.getLogger(ImportController.class);
    private final JsonImportParser parser;
    private final CityService cities;
    private final ImportHistory history;

    public ImportController(JsonImportParser parser, CityService cities, ImportHistory history) {
        this.parser = parser;
        this.cities = cities;
        this.history = history;
    }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public Receipt upload(HttpServletRequest request, Authentication user) {
        long id = history.start(user.getName());
        int count;
        try {
            // Resolve the file here so parser and multipart errors also finalize the history entry.
            var multipart = WebUtils.getNativeRequest(request, MultipartHttpServletRequest.class);
            var file = multipart == null ? null : multipart.getFile("file");
            if (file == null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Выберите файл JSON.");
            count = cities.importCities(parser.parse(file));
        } catch (RuntimeException error) {
            try {
                history.finish(id, null);
            } catch (RuntimeException historyError) {
                LOG.error("Failed to finalize import {} after rollback", id, historyError);
            }
            throw error;
        }
        try {
            history.finish(id, count);
        } catch (RuntimeException error) {
            LOG.error("Import {} committed, but history finalization failed", id, error);
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                "Объекты сохранены. Не удалось обновить историю операции #" + id + ".", error);
        }
        return new Receipt(id, count);
    }

    @GetMapping
    public Page<ImportHistory.Operation> list(Authentication user,
        @RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "10") int size,
        @RequestParam(defaultValue = "false") boolean desc) {
        return history.list(user, page, size, desc);
    }
}
