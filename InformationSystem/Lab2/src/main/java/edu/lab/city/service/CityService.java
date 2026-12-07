package edu.lab.city.service;

import edu.lab.city.domain.*;
import edu.lab.city.dto.CityImportInput;
import edu.lab.city.dto.Requests.*;
import edu.lab.city.repository.ObjectRepository;
import jakarta.validation.Validator;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.web.server.ResponseStatusException;

import java.util.*;

@Service
@Transactional
public class CityService {
    private final ObjectRepository repository;
    private final Validator validator;

    public CityService(ObjectRepository repository, Validator validator) {
        this.repository = repository;
        this.validator = validator;
    }

    public <T> T get(Class<T> type, long id) {
        T result = repository.find(type, id);
        if (result == null) {
            throw new ResponseStatusException(
                HttpStatus.NOT_FOUND, type.getSimpleName() + " #" + id + " not found"
            );
        }
        return result;
    }

    @Transactional(readOnly = true)
    public Page<City> list(
        int page, int size, String column, String value, String sort, boolean desc) {
        var strings = Set.of("name", "governorName", "climate", "government", "standardOfLiving");
        if ((!sort.equals("id") && !strings.contains(sort))
            || (!column.isEmpty() && !strings.contains(column))) {
            throw new IllegalArgumentException("Unknown string column or sort field");
        }
        if (page < 0 || size < 1 || size > 100 || page > Integer.MAX_VALUE / size) {
            throw new IllegalArgumentException("page must be >= 0; size must be 1..100");
        }
        return repository.cities(page, size, column, value, sort, desc);
    }

    @Transactional(readOnly = true)
    public <T> List<T> all(Class<T> type) {
        return repository.all(type);
    }

    private void version(Long actual, Long expected) {
        if (expected == null || !expected.equals(actual)) {
            String message = "Object was changed by another user. Close this dialog and reload before editing.";
            throw new ResponseStatusException(HttpStatus.CONFLICT, message);
        }
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public City saveCity(Long id, CityInput input) {
        repository.lockRegistryWrites();
        return writeCity(id, input);
    }

    private City writeCity(Long id, CityInput input) {
        if (!Float.isFinite(input.area()))
            throw new IllegalArgumentException("area must be finite");
        City city = id == null ? new City() : get(City.class, id);
        if (id != null) version(city.getVersion(), input.version());
        // Existing duplicate names can be kept on edits that leave the name unchanged.
        if (!Objects.equals(city.getName(), input.name()) && repository.cityNameExists(input.name(), id)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Город с таким названием уже существует.");
        }
        city.setName(input.name());
        city.setCoordinates(get(Coordinates.class, input.coordinatesId()));
        city.setArea(input.area());
        city.setPopulation(input.population());
        city.setEstablishmentDate(input.establishmentDate());
        city.setCapital(input.capital());
        city.setMetersAboveSeaLevel(input.metersAboveSeaLevel());
        city.setClimate(input.climate());
        city.setGovernment(input.government());
        city.setStandardOfLiving(input.standardOfLiving());
        city.setGovernor(input.governorId() == null ? null : get(Human.class, input.governorId()));
        if (id == null) return repository.insert(city);
        repository.flush();
        return city;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Coordinates saveCoordinates(Long id, CoordinatesInput input) {
        repository.lockRegistryWrites();
        return writeCoordinates(id, input);
    }

    private Coordinates writeCoordinates(Long id, CoordinatesInput input) {
        if (!Double.isFinite(input.y())) throw new IllegalArgumentException("y must be finite");
        Coordinates point = id == null ? new Coordinates() : get(Coordinates.class, id);
        if (id != null) version(point.getVersion(), input.version());
        // PostgreSQL equality and Java == both treat the two signed zeros as equal.
        boolean unchanged = id != null && Objects.equals(point.getX(), input.x()) && point.getY() == input.y();
        if (!unchanged && repository.coordinatesExist(input.x(), input.y(), id)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Такие координаты уже существуют.");
        }
        point.setX(input.x());
        point.setY(input.y());
        if (id == null) return repository.insert(point);
        repository.flush();
        return point;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Human saveHuman(Long id, HumanInput input) {
        repository.lockRegistryWrites();
        return writeHuman(id, input);
    }

    private Human writeHuman(Long id, HumanInput input) {
        if (!Float.isFinite(input.height()))
            throw new IllegalArgumentException("height must be finite");
        Human person = id == null ? new Human() : get(Human.class, id);
        if (id != null) version(person.getVersion(), input.version());
        person.setName(input.name());
        person.setAge(input.age());
        person.setHeight(input.height());
        person.setBirthday(input.birthday());
        if (id == null) return repository.insert(person);
        repository.flush();
        return person;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public <T> void delete(Class<T> type, long id, long expectedVersion) {
        repository.lockRegistryWrites();
        T object = get(type, id);
        Long actual;
        if (object instanceof City city) {
            actual = city.getVersion();
        } else if (object instanceof Human human) {
            actual = human.getVersion();
        } else {
            actual = ((Coordinates) object).getVersion();
        }
        version(actual, expectedVersion);
        repository.remove(object);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public int importCities(List<CityImportInput> rows) {
        repository.lockRegistryWrites();
        Set<String> names = new HashSet<>();
        for (int i = 0; i < rows.size(); i++) {
            CityImportInput row = rows.get(i);
            try {
                validate(row);
                if (row.coordinates().version() != null
                    || (row.governor() != null && row.governor().version() != null)) {
                    throw new IllegalArgumentException("Поле version задаётся сервером.");
                }
                Coordinates point = writeCoordinates(null, row.coordinates());
                Human person = row.governor() == null ? null : writeHuman(null, row.governor());
                CityInput input = row.toCityInput(point.getId(), person == null ? null : person.getId());
                validate(input);
                if (!names.add(input.name())) {
                    throw new ResponseStatusException(HttpStatus.CONFLICT, "Название повторяется в файле.");
                }
                writeCity(null, input);
            } catch (ResponseStatusException e) {
                throw new ResponseStatusException(e.getStatusCode(), "Запись " + (i + 1) + ". " + e.getReason());
            } catch (IllegalArgumentException e) {
                throw new IllegalArgumentException("Запись " + (i + 1) + ". " + e.getMessage(), e);
            }
        }
        return rows.size();
    }

    private void validate(Object input) {
        if (input == null) throw new IllegalArgumentException("Ожидается объект.");
        var violations = validator.validate(input);
        if (!violations.isEmpty()) {
            String fields = violations.stream().map(v -> v.getPropertyPath().toString())
                .distinct().sorted().collect(java.util.stream.Collectors.joining(", "));
            throw new IllegalArgumentException("Недопустимые значения полей: " + fields);
        }
    }
}
