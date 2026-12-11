// EchoDrive unit tests: the parts that do not need audio, a screen or Windows.
// Run with ctest, or directly: ./echodrive_tests
#include "accessibility.hpp"
#include "economy.hpp"
#include "localization.hpp"
#include "route.hpp"
#include "vehicle_system.hpp"
#include "weather.hpp"

#include <cstdio>
#include <filesystem>
#include <string>
#include <vector>

using namespace echodrive;

namespace {
int failures = 0;
int checks = 0;

void check(bool condition, const std::string& what) {
    ++checks;
    if (!condition) {
        ++failures;
        std::printf("FAIL %s\n", what.c_str());
    }
}

void checkNotBlank(const std::string& value, const std::string& what) {
    check(!value.empty(), what + " is empty");
}

const std::vector<Language> languages{Language::Arabic, Language::English, Language::French,
                                      Language::Spanish, Language::Russian, Language::Japanese};
const std::vector<std::string> codes{"ar", "en", "fr", "es", "ru", "ja"};

void testLocalization() {
    for (std::size_t index = 0; index < languages.size(); ++index) {
        const Language language = languages[index];
        const std::string label = "language " + codes[index] + ": ";
        check(Localization::languageCode(language) == codes[index], label + "code does not match");
        checkNotBlank(Localization::languageName(language), label + "name");
        const UiText text = Localization::ui(language);
        checkNotBlank(text.title, label + "title");
        checkNotBlank(text.welcome, label + "welcome");
        checkNotBlank(text.controlsBody, label + "controls");
        checkNotBlank(text.quitLabel, label + "quit label");
        const std::string summary = Localization::speedSummary(language, 87, 1234, 500);
        check(summary.find("87") != std::string::npos, label + "speed summary drops the speed");
        check(summary.find("1234") != std::string::npos, label + "speed summary drops the distance");
        check(Localization::weather(language, "Rain", "Slow down").find("Rain") != std::string::npos,
              label + "weather line drops the condition name");
        check(Localization::traffic(language, "Congestion").find("Congestion") != std::string::npos,
              label + "traffic line drops the alert");
        checkNotBlank(Localization::selectStreet(language, 5), label + "street prompt");
    }
}

void testRoute() {
    RouteMap route;
    route.load(3);
    const RouteState start = route.state();
    check(start.lengthM > 0, "a loaded street has no length");
    check(start.progressM == 0, "a freshly loaded street is not at the start");
    route.advance(60.0, 1.0);
    const RouteState after = route.state();
    check(after.progressM > 0, "advancing does not move the player");
    check(after.progressM < start.lengthM, "one second of driving passed the whole street");
    route.advance(10000.0, 1000.0);
    check(route.state().progressM <= route.state().lengthM, "progress passed the end of the street");
    route.reset();
    check(route.state().progressM == 0, "reset does not return to the start");
    checkNotBlank(route.render(true), "route render (Arabic)");
    checkNotBlank(route.render(false), "route render (English)");
}

void testWeather() {
    WeatherSystem weather;
    for (int step = 0; step < 24; ++step) {
        checkNotBlank(weather.name(true), "weather name (Arabic)");
        checkNotBlank(weather.name(false), "weather name (English)");
        checkNotBlank(weather.advisory(false), "weather advisory");
        weather.cycle();
    }
    weather.set(Weather::Ice);
    check(weather.state().type == Weather::Ice, "set() did not apply the weather");
    check(weather.state().slippery, "ice is not marked as slippery");
}

void testVehicle() {
    VehicleSystem vehicle;
    vehicle.refuel();
    check(vehicle.setup().fuel >= 99.0, "refuel did not fill the tank");
    vehicle.changeOil();
    check(vehicle.setup().oil >= 99.0, "changing the oil did not fill it");
    const double battery = vehicle.setup().battery;
    vehicle.charge();
    check(vehicle.setup().battery == battery,
          "charging a petrol vehicle changed the battery, which it must not");
    vehicle.upgradeEngine("sport");
    check(vehicle.setup().engine == "sport", "the engine upgrade was not applied");
    checkNotBlank(vehicle.status(true), "vehicle status (Arabic)");
    checkNotBlank(vehicle.status(false), "vehicle status (English)");
    checkNotBlank(vehicle.customize(false), "vehicle customization menu");
    checkNotBlank(vehicle.stations(false), "station list");
    checkNotBlank(energyName(EnergyType::Electric, false), "energy name");
}

void testAccessibility() {
    AccessibilityProfile profile;
    const bool contrast = profile.settings().highContrast;
    profile.toggleContrast();
    check(profile.settings().highContrast != contrast, "toggleContrast did nothing");
    profile.toggleContrast();
    check(profile.settings().highContrast == contrast, "toggleContrast is not reversible");
    const int rate = profile.settings().speechRate;
    profile.speechFaster();
    check(profile.settings().speechRate > rate, "speechFaster did not raise the rate");
    profile.speechSlower();
    check(profile.settings().speechRate == rate, "speechSlower did not restore the rate");
    checkNotBlank(profile.summary(false), "accessibility summary");
    check(!profile.bindings().empty(), "no key bindings were created");
    const auto path = std::filesystem::temp_directory_path() / "echodrive-accessibility-test.json";
    check(profile.save(path.string()), "saving the accessibility profile failed");
    AccessibilityProfile reloaded;
    check(reloaded.load(path.string()), "loading the accessibility profile failed");
    check(reloaded.settings().highContrast == profile.settings().highContrast,
          "the profile did not survive a save/load round trip");
    std::filesystem::remove(path);
}

void testEconomy() {
    EconomySystem economy;
    check(!economy.stations().empty(), "no stations were created");
    check(!economy.contracts().empty(), "no contracts were created");
    check(!economy.parts().empty(), "no parts were created");
    check(economy.calculateFuelPrice(1, 0) > 0, "the fuel price is not positive");
    check(economy.calculateRepairPrice(10.0, 0) > 0, "the repair price is not positive");
    int wallet = 0;
    double fuel = 10.0;
    check(!economy.buyFuel(1, 5.0, wallet, fuel), "buying fuel with an empty wallet succeeded");
    checkNotBlank(economy.stationSummary(false), "station summary");
    checkNotBlank(economy.contractSummary(false), "contract summary");
}
}  // namespace

int main() {
    testLocalization();
    testRoute();
    testWeather();
    testVehicle();
    testAccessibility();
    testEconomy();
    std::printf("\n%d checks, %d failed\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
