package edu.lab.city.dto;

import edu.lab.city.domain.*;
import edu.lab.city.dto.Requests.*;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import java.time.LocalDateTime;

public record CityImportInput(
    String name,
    @NotNull @Valid CoordinatesInput coordinates,
    Float area,
    Long population,
    LocalDateTime establishmentDate,
    Boolean capital,
    Long metersAboveSeaLevel,
    Climate climate,
    Government government,
    StandardOfLiving standardOfLiving,
    @Valid HumanInput governor
) {
    public CityInput toCityInput(Long coordinatesId, Long governorId) {
        return new CityInput(name, coordinatesId, area, population, establishmentDate, capital,
            metersAboveSeaLevel, climate, government, standardOfLiving, governorId, null);
    }
}
