# Formulación generada por OptiMUS-0.3

Fuente: `state_5_objective_modeled.json`. Texto reproducido tal como lo generó la herramienta, sin correcciones.

## Objetivo

Minimize the total cost, i.e., the sum of truck fixed costs, distance (per‑km) costs, driver (per‑hour) costs, service fares, storage costs, and split‑penalty costs.

```latex
$\displaystyle \min\; \Bigg[ \sum_{k=1}^{\text{NumVehicles}} \bigl( \text{FixedCost}_{k}\, \text{truckUsed}_{k} \;+\; \text{distanceCost}_{k} \;+\; \text{driverCost}_{k} \bigr) \;+\; \sum_{m=1}^{\text{NumShipments}} \sum_{p=1}^{\text{NumProducts}} \sum_{s=1}^{\text{NumServices}} \text{ServiceDelivered}_{mps}\; \text{ServiceFare}_{sp} \;+\; \sum_{i=1}^{\text{NumLocations}} \text{splitPenaltyCost}_{i} \Bigg]$
```

## Variables

| Variable | Dimensiones | Tipo | Definición |
|---|---|---|---|
| `DirectDelivered` | NumShipments, NumProducts | continuous | Quantity of product p of shipment m that is delivered directly by trucks without using any scheduled service |
| `ServiceDelivered` | NumShipments, NumProducts, NumServices | continuous | Quantity of product p of shipment m that is transported using scheduled service s |
| `yOnTruck` | NumVehicles, NumShipments, NumProducts, Horizon | continuous | Amount (in product units) of product p from shipment m that is present on truck k at time t |
| `wOnTruckComp` | NumVehicles, NumCompartments, NumProducts, Horizon | continuous | Amount (in product units) of product p that is placed in compartment c of truck k at time t (aggregated over all shipments). |
| `uOnTruckComp` | NumVehicles, NumCompartments, NumProducts, Horizon | binary | Binary indicator that equals 1 if product p is present in compartment c of truck k at time t (i.e., the amount of product p in that compartment at that time is positive). |
| `visitsTruckLocation` | NumVehicles, NumLocations | binary | Binary indicator that equals 1 if truck k visits customer location i (either to pick‑up or to deliver) at any time during the planning horizon |
| `extraTrucks` | NumLocations | integer | Number of trucks visiting location i beyond the first one (zero if at most one truck visits the location) |
| `splitPenaltyCost` | NumLocations | continuous | Monetary split‑penalty cost incurred at location i |
| `routeStart` | NumVehicles | continuous | Start time of the route of truck k (earliest time at which truck k performs any activity). |
| `routeEnd` | NumVehicles | continuous | Finish time of the route of truck k (latest time at which truck k performs any activity). |
| `travel` | NumVehicles, NumLocations, NumLocations | binary | Binary indicator that equals 1 if truck k travels directly from location i to location j as two successive stops in its route. |
| `arrivalTime` | NumVehicles, NumLocations | continuous | Time at which truck k arrives at location i (defined only if the location is visited). |
| `routeLength` | NumVehicles | continuous | Total distance travelled by truck k (sum of distances of all travelled arcs). |
| `visit` | NumVehicles, NumLocations | binary | Binary indicator that equals 1 if truck k performs any operation (pickup, loading, unloading or delivery) at location i during the planning horizon. |
| `departTime` | NumVehicles, NumLocations | continuous | Time at which truck k departs from location i after completing the required service time. |
| `isPort` | NumLocations | binary | Parameter equal to 1 if location i is a port (i.e., appears as an origin or destination port of any scheduled service), otherwise 0. |
| `deliveredQty` | NumVehicles, NumLocations, NumProducts | continuous | Quantity of product p that truck k delivers to customer location i (final delivery). |
| `portVisitUsed` | NumVehicles, NumServices | binary | Indicates whether truck k visits the origin port of service s (and loads cargo for that service). |
| `loadStartTime` | NumVehicles, NumServices | continuous | Start time of loading cargo onto scheduled service s by truck k (the moment loading begins at the origin port of the service). |
| `destPortVisit` | NumVehicles, NumServices | binary | Binary indicator that equals 1 if truck k visits the destination port of service s (to pick up cargo that has been transported by that service). |
| `loadStartTimeDest` | NumVehicles, NumServices | continuous | Start time of the loading operation performed by truck k at the destination port of service s (i.e., the time when the truck begins to unload the cargo that arrived by the scheduled service). |
| `serviceCost` | NumShipments, NumProducts, NumServices | continuous | Monetary cost incurred for transporting product p of shipment m using scheduled service s |
| `truckUsed` | NumVehicles | binary | Indicates whether truck k is used (performs any activity) during the planning horizon |
| `driverCost` | NumVehicles | continuous | Driver cost incurred by truck k; equals the hourly driver cost multiplied by the total duration of the truck's route. |
| `distanceCost` | NumVehicles | continuous | Distance cost incurred by truck k; equal to the per‑kilometre cost multiplied by the total kilometres driven by that truck. |

## Restricciones

**1.** For every shipment m and product p, the sum of the quantities delivered directly by trucks plus the quantities shipped via any scheduled service s must equal the total demand Demand[m][p].

```latex
$\forall m \in \{1,\dots,NumShipments\},\ \forall p \in \{1,\dots,NumProducts\}:\; DirectDelivered[m,p] + \sum_{s=1}^{NumServices} ServiceDelivered[m,p,s] = Demand[m,p]$
```

**2.** All decision variables representing quantities of product p shipped (whether directly or via a service) must be non‑negative.

```latex
$\forall m\in\{1,\dots,NumShipments\},\forall p\in\{1,\dots,NumProducts\}: DirectDelivered[m,p] \ge 0;\; \forall m\in\{1,\dots,NumShipments\},\forall p\in\{1,\dots,NumProducts\},\forall s\in\{1,\dots,NumServices\}: ServiceDelivered[m,p,s] \ge 0$
```

**3.** For each truck k, at any moment the total weight of all products loaded on the truck cannot exceed VehicleMaxWeight[k].

```latex
$\forall k \in \{1,\dots,NumVehicles\},\ \forall t \in [0,\text{Horizon}]:\ \sum_{m=1}^{NumShipments}\sum_{p=1}^{NumProducts} UnitWeight[p]\; y\_{k,m,p}(t) \le VehicleMaxWeight[k]$
```

**4.** auxiliar

```latex
$\forall k,m,p,t:\ y\_{k,m,p}(t) \ge 0$
```

**5.** auxiliar

```latex
$\forall k,m,p:\ y\_{k,m,p}(t)=0 \ \text{for all } t < \text{pickupTime}_{k,m}$
```

**6.** auxiliar

```latex
$\forall k,m,p:\ y\_{k,m,p}(t)=0 \ \text{for all } t > \text{deliveryTime}_{k,m}$
```

**7.** auxiliar

```latex
$\forall k,m,p:\ y\_{k,m,p}(t) \le DirectDelivered[m,p] \cdot \mathbf{1}_{\{\text{truck }k\text{ carries shipment }m\text{ directly}\}} + \sum_{s=1}^{NumServices} ServiceDelivered[m,p,s]\cdot \mathbf{1}_{\{\text{truck }k\text{ carries shipment }m\text{ on service }s\}}$
```

**8.** For each truck k and each of its compartments c, the total weight of the products placed in compartment c at any time cannot exceed CompWeightCap[k][c].

```latex
$\forall k\in\{1,\dots,NumVehicles\},\;\forall c\in\{1,\dots,NumCompartments\},\;\forall t\in\{1,\dots,Horizon\}:\;\sum_{p=1}^{NumProducts} UnitWeight[p]\, wOnTruckComp[k][c][p][t] \le CompWeightCap[k][c]$
```

**9.** auxiliar

```latex
$\forall k\in\{1,\dots,NumVehicles\},\;\forall p\in\{1,\dots,NumProducts\},\;\forall t\in\{1,\dots,Horizon\}:\;\sum_{c=1}^{NumCompartments} wOnTruckComp[k][c][p][t] = \sum_{m=1}^{NumShipments} yOnTruck[k][m][p][t]$
```

**10.** For each truck k and each compartment c, the total volume of the products placed in compartment c at any time cannot exceed CompVolumeCap[k][c].

```latex
$\forall k=1\dots\text{NumVehicles},\ \forall c=1\dots\text{NumCompartments},\ \forall t\in\text{Time}:\ \sum_{p=1}^{\text{NumProducts}} \text{UnitVolume}_{p}\, wOnTruckComp_{k,c,p,t}\ \le \ \text{CompVolumeCap}_{k,c}$
```

**11.** A product p may be assigned to compartment c of truck k only if the compartment type is allowed, i.e. ProductAllowedInType[p][CompType[k][c]] = 1.

```latex
$\forall k \in \{1,\dots,NumVehicles\},\; \forall c \in \{1,\dots,NumCompartments\},\; \forall p \in \{1,\dots,NumProducts\},\; \forall t \in [0,\,Horizon]:\; wOnTruckComp_{k,c,p,t} \le \frac{CompWeightCap_{k,c}}{UnitWeight_{p}} \;\cdot\; ProductAllowedInType_{p,\,CompType_{k,c}}$
```

**12.** If two different products p and q are loaded together in the same compartment c of a truck at the same time, then they must be compatible, i.e. ProductsCompatible[p][q] = 1.

```latex
$\forall k\in\{1,\dots,NumVehicles\},\ \forall c\in\{1,\dots,NumCompartments\},\ \forall t\in\{0,\dots,Horizon\},\ \forall p,q\in\{1,\dots,NumProducts\},\ p\neq q:\; uOnTruckComp_{k,c,p,t}+uOnTruckComp_{k,c,q,t}\le 1 \;\text{if } ProductsCompatible_{p,q}=0$
```

**13.** auxiliar

```latex
$\forall k,c,p,t:\; wOnTruckComp_{k,c,p,t}\le M_{p}\, uOnTruckComp_{k,c,p,t}$
```

**14.** auxiliar

```latex
$\forall k,c,p,q,t:\; uOnTruckComp_{k,c,p,t}+uOnTruckComp_{k,c,q,t}\le 1 \quad\text{if } ProductsCompatible_{p,q}=0$
```

**15.** For each customer location i, the number of distinct trucks that visit i (either to pick up or to deliver) cannot exceed MaxVehiclesPerCustomer.

```latex
$\forall i:\;\sum_{k=1}^{NumVehicles} \text{visitsTruckLocation}[k,i] \le \text{MaxVehiclesPerCustomer}$
```

**16.** auxiliar

```latex
$\forall k,i:\;\sum_{\substack{m=1}^{NumShipments} \;\text{s.t.}\; ShipmentOrigin[m]=i} \sum_{p=1}^{NumProducts} \sum_{t=0}^{Horizon} yOnTruck[k,m,p,t] \le M \; visitsTruckLocation[k,i]$
```

**17.** auxiliar

```latex
$\forall k,i:\;\sum_{\substack{m=1}^{NumShipments} \;\text{s.t.}\; ShipmentDestination[m]=i} \sum_{p=1}^{NumProducts} \sum_{t=0}^{Horizon} yOnTruck[k,m,p,t] \le M \; visitsTruckLocation[k,i]$
```

**18.** If more than one truck visits a customer location, each additional truck beyond the first incurs a penalty; the total split‑penalty cost for location i must be at least (NumberOfVisitingTrucks[i] − 1) × SplitPenalty.

```latex
$\forall i\in\{1,\dots,NumLocations\}:\; splitPenaltyCost[i] \ge SplitPenalty \bigl(\sum_{k=1}^{NumVehicles} visitsTruckLocation[k,i] - 1\bigr)$
```

**19.** auxiliar

```latex
$\forall i:\; extraTrucks[i] \ge \sum_{k=1}^{NumVehicles} visitsTruckLocation[k,i] - 1$
```

**20.** auxiliar

```latex
$\forall i:\; extraTrucks[i] \ge 0$
```

**21.** auxiliar

```latex
$\forall i:\; splitPenaltyCost[i] = SplitPenalty \cdot extraTrucks[i]$
```

**22.** The start time of a truck’s route must be no earlier than VehicleAvailable[k] and the finish time of its last activity must be ≤ Horizon.

```latex
$\forall k \in \{1,\dots,NumVehicles\}: \; routeStart[k] \ge VehicleAvailable[k] \;\text{ and }\; routeEnd[k] \le Horizon$
```

**23.** Travel between any two successive visited locations i and j by truck k must consume at least TravelTime[i][j] hours, and the distance traveled adds Distance[i][j] km to the route length.

```latex
$\forall k \in \{1,\dots,\text{NumVehicles}\},\; \forall i,j \in \{1,\dots,\text{NumLocations}\}: \; \text{arrivalTime}_{k,j} \ge \text{arrivalTime}_{k,i} + \text{TravelTime}_{i,j} - M\,(1-\text{travel}_{k,i,j}) \;\;\text{and}\;\; \text{routeLength}_{k}=\sum_{i=1}^{\text{NumLocations}}\sum_{j=1}^{\text{NumLocations}} \text{Distance}_{i,j}\,\text{travel}_{k,i,j}$
```

**24.** auxiliar

```latex
$\forall k,i,j:\; \text{travel}_{k,i,j} \le \text{visitsTruckLocation}_{k,i}$
```

**25.** auxiliar

```latex
$\forall k,i,j:\; \text{travel}_{k,i,j} \le \text{visitsTruckLocation}_{k,j}$
```

**26.** auxiliar

```latex
$\forall k,i:\; \text{arrivalTime}_{k,i} \ge \text{VehicleAvailable}_{k} \; - \; M\,(1-\text{visitsTruckLocation}_{k,i})$
```

**27.** auxiliar

```latex
$\forall k:\; \text{routeEnd}_{k} \ge \text{arrivalTime}_{k,i} \;\;\forall i$
```

**28.** auxiliar

```latex
$\forall k:\; \text{routeStart}_{k} \le \text{arrivalTime}_{k,i} \;\;\forall i$
```

**29.** auxiliar

```latex
$\forall k:\; \text{routeLength}_{k} \ge 0$
```

**30.** Whenever a truck performs an operation at a location, a service time is added: CustomerPickupTime for customer pickups, PortServiceTime for any port operation.

```latex
$\forall k \in \{1,\dots,NumVehicles\},\; \forall i \in \{1,\dots,NumLocations\}:\; departTime_{k,i} = arrivalTime_{k,i} + \bigl((1-\text{isPort}_i)\,\text{CustomerPickupTime} + \text{isPort}_i\,\text{PortServiceTime}\bigr)\, visit_{k,i}$
```

**31.** auxiliar

```latex
$\forall k,i:\; visit_{k,i} \ge \sum_{j=1}^{NumLocations} travel_{k,i,j}$
```

**32.** auxiliar

```latex
$\forall k,i:\; visit_{k,i} \ge \sum_{j=1}^{NumLocations} travel_{k,j,i}$
```

**33.** auxiliar

```latex
$\forall k:\; \sum_{i=1}^{NumLocations} visit_{k,i} \le 1 \;\text{if}\; routeStart_{k}=\text{Horizon}$
```

**34.** auxiliar

```latex
$\forall k,i:\; departTime_{k,i} \le Horizon \cdot visit_{k,i} + (1-visit_{k,i})\,M$
```

**35.** When a truck delivers product p to its final customer location, an unloading time of UnloadRate × quantity_delivered(p) hours must be added.

```latex
$\forall k\in\{1,\dots,NumVehicles\},\;\forall i\in\{1,\dots,NumLocations\}:\; departTime_{k,i}\;\ge\; arrivalTime_{k,i}\;+\; UnloadRate\;\sum_{p=1}^{NumProducts} deliveredQty_{k,i,p}$
```

**36.** auxiliar

```latex
$\forall i\in\{1,\dots,NumLocations\},\;\forall p\in\{1,\dots,NumProducts\}:\; \sum_{k=1}^{NumVehicles} deliveredQty_{k,i,p}\;=\;\sum_{m:\;ShipmentDestination[m]=i}\Bigl( DirectDelivered_{m,p}\;+\;\sum_{s=1}^{NumServices} ServiceDelivered_{m,p,s}\Bigr)$
```

**37.** If a truck delivers cargo to the origin port of service s, it must arrive at that port no later than the loading close time LoadClose[s].

```latex
$\forall k \in \{1,\dots,NumVehicles\},\; \forall s \in \{1,\dots,NumServices\}:\; arrivalTime_{k,\,ServiceOriginPort_{s}} \leq LoadClose_{s} + Horizon \cdot (1 - portVisitUsed_{k,s})$
```

**38.** auxiliar

```latex
$\forall k,s:\; portVisitUsed_{k,s} \leq visitsTruckLocation_{k,\,ServiceOriginPort_{s}}$
```

**39.** Loading onto service s may only occur during the loading window [LoadOpen[s], LoadClose[s]]; if a truck arrives earlier it may wait but cannot start loading after LoadClose[s].

```latex
$\forall k\in\{1,\dots,NumVehicles\},\;\forall s\in\{1,\dots,NumServices\}:\;\;\text{portVisitUsed}_{k,s}=1 \;\Rightarrow\; LoadOpen_{s}\le loadStartTime_{k,s}\le LoadClose_{s} \;\land\; loadStartTime_{k,s}\ge arrivalTime_{k,\,ServiceOriginPort_{s}} \;\land\; departTime_{k,\,ServiceOriginPort_{s}} = loadStartTime_{k,s}+PortServiceTime$
```

**40.** auxiliar

```latex
$\forall k,s:\; loadStartTime_{k,s} \ge arrivalTime_{k,\,ServiceOriginPort_{s}} - M\,(1-\text{portVisitUsed}_{k,s})$
```

**41.** auxiliar

```latex
$\forall k,s:\; loadStartTime_{k,s} \ge LoadOpen_{s} - M\,(1-\text{portVisitUsed}_{k,s})$
```

**42.** auxiliar

```latex
$\forall k,s:\; loadStartTime_{k,s} \le LoadClose_{s} + M\,(1-\text{portVisitUsed}_{k,s})$
```

**43.** auxiliar

```latex
$\forall k,s:\; departTime_{k,\,ServiceOriginPort_{s}} \le loadStartTime_{k,s}+PortServiceTime + M\,(1-\text{portVisitUsed}_{k,s})$
```

**44.** auxiliar

```latex
$\forall k,s:\; departTime_{k,\,ServiceOriginPort_{s}} \ge loadStartTime_{k,s}+PortServiceTime - M\,(1-\text{portVisitUsed}_{k,s})$
```

**45.** Cargo placed on service s becomes available for pickup at the destination port only after time ServiceArrival[s] + HandlingTime.

```latex
$\forall k \in \{1,\dots,NumVehicles\},\ \forall s \in \{1,\dots,NumServices\}:\ \text{arrivalTime}_{k,\,\text{ServiceDestPort}_s} \ge \text{ServiceArrival}_s + \text{HandlingTime} - M\,(1-\text{destPortVisit}_{k,s})$
```

**46.** auxiliar

```latex
$\forall k,s:\ \text{destPortVisit}_{k,s} \le \text{visit}_{k,\,\text{ServiceDestPort}_s}$
```

**47.** A truck that picks up cargo from the destination port of service s cannot start its loading operation before the availability time ServiceArrival[s] + HandlingTime.

```latex
$\forall k \in \{1,\dots,NumVehicles\},\;\forall s \in \{1,\dots,NumServices\}:\; destPortVisit_{k,s}=1 \;\Rightarrow\; loadStartTimeDest_{k,s} \ge ServiceArrival_{s}+HandlingTime$
```

**48.** auxiliar

```latex
$\forall k, s:\; loadStartTimeDest_{k,s} \ge arrivalTime_{k, ServiceDestPort_{s}} - Horizon\,(1- destPortVisit_{k,s})$
```

**49.** auxiliar

```latex
$\forall k, s:\; loadStartTimeDest_{k,s} \ge ServiceArrival_{s}+HandlingTime - Horizon\,(1- destPortVisit_{k,s})$
```

**50.** auxiliar

```latex
$\forall k, s:\; loadStartTimeDest_{k,s} \le Horizon$
```

**51.** For each shipment portion that is routed through a service s, the quantity assigned to that service is charged at ServiceFare[s][p] per unit of product p.

```latex
$\forall m \in \{1,\dots,NumShipments\}, \forall p \in \{1,\dots,NumProducts\}, \forall s \in \{1,\dots,NumServices\}: \; serviceCost[m,p,s] = ServiceFare[s][p] \times ServiceDelivered[m,p,s]$
```

**52.** If a truck is used (i.e., performs any activity), its fixed cost FixedCost[k] is incurred; otherwise no fixed cost is charged.

```latex
$\forall k \in \{1,\dots,NumVehicles\}: \; \text{FixedCost}[k] \cdot \text{truckUsed}[k]$
```

**53.** auxiliar

```latex
$\forall k,\; \forall i:\; \text{truckUsed}[k] \ge \text{visit}[k,i]$
```

**54.** auxiliar

```latex
$\forall k:\; \text{truckUsed}[k] \le \sum_{i=1}^{NumLocations} \text{visit}[k,i]$
```

**55.** The total driver cost for a used truck k equals CostPerHour[k] multiplied by the total route duration (including travel, service, waiting, and loading/unloading times).

```latex
$\forall k\in\{1,\dots,NumVehicles\}:\; driverCost[k] = CostPerHour[k]\,\bigl(routeEnd[k] - routeStart[k]\bigr)$
```

**56.** The total distance cost for a used truck k equals CostPerKm[k] multiplied by the total kilometres driven (including empty travel to the first pick‑up).

```latex
$\forall k \in \{1,\dots,NumVehicles\}: \; distanceCost[k] = CostPerKm[k] \times routeLength[k]$
```
